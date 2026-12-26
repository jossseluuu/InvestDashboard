import { FormEvent, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { ErrorBox, Field, Notice } from "../components/ui";

export function LoginPage() {
  const t = useT();
  const { login, user } = useAuth();
  const nav = useNavigate();
  const loc = useLocation() as { state?: { from?: string } };
  const status = useApi<{ has_users: boolean; registration_open: boolean }>("/auth/status");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [needTotp, setNeedTotp] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to={loc.state?.from || "/"} replace />;
  if (status.data && !status.data.has_users) return <Navigate to="/register" replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await login(email, password, needTotp ? totp : undefined);
      if (r === "totp") setNeedTotp(true);
      else nav(loc.state?.from || "/", { replace: true });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth-wrap">
      <form className="card auth-card stack" onSubmit={submit}>
        <h1>InvestDashboard</h1>
        <p className="muted">Todo tu patrimonio, en un solo sitio.</p>
        <ErrorBox error={error} />
        <Field label={t("Correo electrónico")}><input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field label={t("Contraseña")}><input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        {needTotp && (
          <Field label={t("Código 2FA")} help="Código de 6 dígitos de tu app de autenticación.">
            <input inputMode="numeric" autoComplete="one-time-code" autoFocus required value={totp} onChange={(e) => setTotp(e.target.value)} />
          </Field>
        )}
        <button className="primary" disabled={busy}>{busy ? "…" : t("Entrar")}</button>
        {status.data?.registration_open && <p className="small">¿No tienes cuenta? <Link to="/register">{t("Crear cuenta")}</Link></p>}
      </form>
    </div>
  );
}

export function RegisterPage() {
  const t = useT();
  const { register, user } = useAuth();
  const nav = useNavigate();
  const status = useApi<{ has_users: boolean; registration_open: boolean }>("/auth/status");
  const [f, setF] = useState({ email: "", password: "", display_name: "", household_name: "", base_currency: "EUR" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (user) return <Navigate to="/" replace />;
  const closed = !!status.data && status.data.has_users && !status.data.registration_open;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await register(f);
      nav("/", { replace: true });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((o) => ({ ...o, [k]: e.target.value }));

  return (
    <div className="auth-wrap">
      <form className="card auth-card stack" onSubmit={submit}>
        <h1>{t("Crear cuenta")}</h1>
        {status.data && !status.data.has_users && <Notice kind="info">Primer usuario: serás el titular (owner) del hogar. Después el registro queda cerrado; los demás miembros se invitan desde Ajustes.</Notice>}
        {closed && <Notice>El registro está cerrado. Pide al titular del hogar que te invite.</Notice>}
        <ErrorBox error={error} />
        <Field label="Nombre"><input value={f.display_name} onChange={set("display_name")} /></Field>
        <Field label={t("Correo electrónico")}><input type="email" required value={f.email} onChange={set("email")} autoComplete="username" /></Field>
        <Field label={t("Contraseña")} help="Mínimo 10 caracteres combinando al menos 3 de: minúsculas, mayúsculas, números y símbolos."><input type="password" required value={f.password} onChange={set("password")} autoComplete="new-password" /></Field>
        <Field label="Nombre del hogar"><input value={f.household_name} onChange={set("household_name")} placeholder="Mi patrimonio" /></Field>
        <Field label="Divisa base"><input value={f.base_currency} onChange={set("base_currency")} maxLength={3} /></Field>
        <button className="primary" disabled={busy || closed}>{t("Crear cuenta")}</button>
        <p className="small"><Link to="/login">{t("Entrar")}</Link></p>
      </form>
    </div>
  );
}

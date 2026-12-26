import { useEffect, useState } from "react";
import { api, token } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useAuth } from "../lib/auth";
import { useT } from "../lib/i18n";
import { usePrefs } from "../lib/prefs";
import { date } from "../lib/format";
import type { Household } from "../lib/types";
import { Async, Card, ErrorBox, Field, Notice, PageHeader, Select, Status, Table, Tabs } from "../components/ui";

const RESIDENCES: Record<string, string> = {
  "ES-common": "Territorio común", "ES-AN": "Andalucía", "ES-AR": "Aragón", "ES-AS": "Asturias", "ES-IB": "Illes Balears", "ES-CN": "Canarias",
  "ES-CB": "Cantabria", "ES-CL": "Castilla y León", "ES-CM": "Castilla-La Mancha", "ES-CT": "Cataluña", "ES-EX": "Extremadura", "ES-GA": "Galicia",
  "ES-MD": "Madrid", "ES-MC": "Murcia", "ES-RI": "La Rioja", "ES-VC": "Comunitat Valenciana", "ES-CE": "Ceuta", "ES-ML": "Melilla",
  "ES-NA": "Navarra (foral)", "ES-PV": "País Vasco (foral)", "ES-BI": "Bizkaia (foral)", "ES-SS": "Gipuzkoa (foral)", "ES-VI": "Álava (foral)", "non-resident": "No residente",
};
const ROLES: Record<string, string> = { owner: "Titular (administra)", member: "Miembro (edita)", viewer: "Solo lectura" };

function useMsg() {
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setMsg(null); setErr(null);
    try { await fn(); setMsg(ok); } catch (e) { setErr((e as Error).message); }
  };
  const view = <>{err && <ErrorBox error={err} />}{msg && <Notice kind="ok">{msg}</Notice>}</>;
  return { run, view };
}

export default function Settings() {
  const t = useT();
  const { user } = useAuth();
  const [tab, setTab] = useState<"profile" | "security" | "household" | "audit">("profile");
  return (
    <>
      <PageHeader title={t("Ajustes")} />
      <Tabs value={tab} onChange={setTab} tabs={[["profile", "Perfil y notificaciones"], ["security", "Seguridad"], ["household", "Hogar y miembros"], ...(user?.role === "owner" ? [["audit", "Registro de actividad"] as ["audit", string]] : [])]} />
      {tab === "profile" && <Profile />}
      {tab === "security" && <Security />}
      {tab === "household" && <HouseholdTab />}
      {tab === "audit" && <Audit />}
    </>
  );
}

function Profile() {
  const { user, refresh } = useAuth();
  const prefs = usePrefs();
  const s = (user?.settings ?? {}) as Record<string, unknown>;
  const [f, setF] = useState({ display_name: user?.display_name ?? "", locale: user?.locale ?? "es", tax_residence: user?.tax_residence ?? "ES-common", telegram_chat_id: String(s.telegram_chat_id ?? ""), notify_email: String(s.notify_email ?? ""), weekly_summary: Boolean(s.weekly_summary), monthly_summary: Boolean(s.monthly_summary) });
  const m = useMsg();
  const save = () => m.run(async () => {
    await api.put("/auth/me", { display_name: f.display_name, locale: f.locale, tax_residence: f.tax_residence, settings: { telegram_chat_id: f.telegram_chat_id || null, notify_email: f.notify_email || null, weekly_summary: f.weekly_summary, monthly_summary: f.monthly_summary } });
    prefs.set({ lang: f.locale as "es" | "en" });
    await refresh();
  }, "Guardado.");
  return (
    <Card title="Perfil">
      {m.view}
      <div className="form-grid">
        <Field label="Nombre"><input value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} /></Field>
        <Field label="Correo"><input value={user?.email ?? ""} disabled /></Field>
        <Field label="Idioma"><Select value={f.locale} onChange={(v) => setF({ ...f, locale: v })} options={{ es: "Español", en: "English" }} /></Field>
        <Field label="Residencia fiscal" help="Las CCAA forales no están implementadas en el motor fiscal."><Select value={f.tax_residence} onChange={(v) => setF({ ...f, tax_residence: v })} options={RESIDENCES} /></Field>
      </div>
      <h3 style={{ margin: "16px 0 8px" }}>Notificaciones</h3>
      <div className="form-grid">
        <Field label="Telegram chat ID" help="Habla con el bot configurado en el servidor y pega aquí tu chat ID."><input value={f.telegram_chat_id} onChange={(e) => setF({ ...f, telegram_chat_id: e.target.value })} /></Field>
        <Field label="Correo para avisos"><input type="email" value={f.notify_email} onChange={(e) => setF({ ...f, notify_email: e.target.value })} /></Field>
      </div>
      <div className="row" style={{ marginTop: 8 }}>
        <label className="inline-check"><input type="checkbox" checked={f.weekly_summary} onChange={(e) => setF({ ...f, weekly_summary: e.target.checked })} /> Resumen semanal</label>
        <label className="inline-check"><input type="checkbox" checked={f.monthly_summary} onChange={(e) => setF({ ...f, monthly_summary: e.target.checked })} /> Resumen mensual</label>
      </div>
      <div className="row end" style={{ marginTop: 10 }}><button className="primary" onClick={save}>Guardar</button></div>
    </Card>
  );
}

function Security() {
  const { user, refresh, logout } = useAuth();
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string; qr_svg: string } | null>(null);
  const [code, setCode] = useState("");
  const [dis, setDis] = useState({ password: "", code: "" });
  const m = useMsg();
  return (
    <div className="grid cols-2">
      <Card title="Cambiar contraseña">
        {m.view}
        <div className="stack">
          <Field label="Contraseña actual"><input type="password" autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></Field>
          <Field label="Nueva contraseña" help="Mínimo 10 caracteres combinando 3 de: minúsculas, mayúsculas, números, símbolos."><input type="password" autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></Field>
          <div className="row end"><button className="primary" disabled={!pw.current_password || !pw.new_password} onClick={() => m.run(async () => {
            const r = await api.post<{ token?: string }>("/auth/password", pw);
            if (r?.token) token.set(r.token);
            setPw({ current_password: "", new_password: "" });
          }, "Contraseña cambiada. Las demás sesiones se han cerrado.")}>Cambiar</button></div>
        </div>
        <hr style={{ border: 0, borderTop: "1px solid var(--border)", margin: "16px 0" }} />
        <button className="danger" onClick={() => m.run(async () => { await api.post("/auth/logout-all"); logout(); }, "")}>Cerrar sesión en todos los dispositivos</button>
      </Card>
      <Card title="Verificación en dos pasos (2FA)" tools={user?.totp_enabled ? <Status level="good">Activada</Status> : <Status level="warning">Desactivada</Status>}>
        {!user?.totp_enabled ? (
          !setup ? (
            <>
              <p className="small">Protege tu patrimonio con un código de una app de autenticación (Aegis, Google Authenticator, 1Password…).</p>
              <button className="primary" onClick={() => m.run(async () => setSetup(await api.post("/auth/2fa/setup")), "Escanea el código QR.")}>Configurar 2FA</button>
            </>
          ) : (
            <div className="stack">
              <div style={{ background: "#fff", padding: 10, width: 220, borderRadius: 8 }} dangerouslySetInnerHTML={{ __html: setup.qr_svg }} />
              <div className="small">O introduce la clave manualmente: <code>{setup.secret}</code></div>
              <Field label="Código de 6 dígitos"><input inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
              <button className="primary" disabled={code.length < 6} onClick={() => m.run(async () => {
                const r = await api.post<{ token: string }>("/auth/2fa/enable", { code });
                token.set(r.token);
                setSetup(null);
                await refresh();
              }, "2FA activada.")}>Activar</button>
            </div>
          )
        ) : (
          <div className="stack">
            <p className="small">Para desactivarla introduce tu contraseña y un código actual.</p>
            <Field label="Contraseña"><input type="password" value={dis.password} onChange={(e) => setDis({ ...dis, password: e.target.value })} /></Field>
            <Field label="Código 2FA"><input inputMode="numeric" value={dis.code} onChange={(e) => setDis({ ...dis, code: e.target.value })} /></Field>
            <button className="danger" onClick={() => m.run(async () => { await api.post("/auth/2fa/disable", dis); await refresh(); }, "2FA desactivada.")}>Desactivar 2FA</button>
          </div>
        )}
      </Card>
    </div>
  );
}

function HouseholdTab() {
  const { user, refresh } = useAuth();
  const hh = useApi<Household>("/auth/household");
  const [f, setF] = useState({ name: "", base_currency: "EUR" });
  const [nm, setNm] = useState({ email: "", display_name: "", password: "", role: "member" });
  const m = useMsg();
  const isOwner = user?.role === "owner";
  useEffect(() => { if (hh.data) setF({ name: hh.data.name, base_currency: hh.data.base_currency }); }, [hh.data]);
  return (
    <Async state={hh}>
      {(h) => (
        <div className="stack" style={{ gap: 14 }}>
          {m.view}
          <Card title="Hogar">
            <div className="form-grid">
              <Field label="Nombre"><input value={f.name} disabled={!isOwner} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
              <Field label="Divisa base" help="Todas las cifras agregadas se expresan en esta divisa."><input value={f.base_currency} disabled={!isOwner} maxLength={3} onChange={(e) => setF({ ...f, base_currency: e.target.value.toUpperCase() })} /></Field>
              {isOwner && <div className="field"><span>&nbsp;</span><button className="primary" onClick={() => m.run(async () => { await api.put("/auth/household", f); await refresh(); hh.reload(); }, "Hogar actualizado.")}>Guardar</button></div>}
            </div>
          </Card>
          <Card title="Miembros" hint="Cada miembro tiene su propia fiscalidad; las cuentas pueden tener varios titulares con su porcentaje.">
            <Table rows={h.members} rowKey={(x) => x.id} cols={[
              { key: "display_name", label: "Nombre", render: (x) => <>{x.display_name}<div className="small muted">{x.email}</div></> },
              { key: "role", label: "Rol", render: (x) => (isOwner && x.id !== user?.id ? <Select value={x.role} onChange={(v) => m.run(async () => { await api.put(`/auth/household/members/${x.id}`, { role: v }); hh.reload(); }, "Rol actualizado.")} options={ROLES} /> : ROLES[x.role]) },
              { key: "tax_residence", label: "Residencia fiscal", render: (x) => (isOwner ? <Select value={x.tax_residence} onChange={(v) => m.run(async () => { await api.put(`/auth/household/members/${x.id}`, { role: x.role, tax_residence: v }); hh.reload(); }, "Actualizado.")} options={RESIDENCES} /> : RESIDENCES[x.tax_residence] ?? x.tax_residence) },
              { key: "totp_enabled", label: "2FA", render: (x) => (x.totp_enabled ? <Status level="good">sí</Status> : <Status level="warning">no</Status>) },
              { key: "x", label: "", render: (x) => isOwner && x.id !== user?.id && <button className="small danger" onClick={() => window.confirm(`¿Quitar a ${x.display_name} del hogar?`) && m.run(async () => { await api.del(`/auth/household/members/${x.id}`); hh.reload(); }, "Miembro eliminado.")}>✕</button> },
            ]} />
            {isOwner && (
              <>
                <h3 style={{ margin: "14px 0 8px" }}>Añadir miembro</h3>
                <div className="form-grid">
                  <Field label="Correo"><input type="email" value={nm.email} onChange={(e) => setNm({ ...nm, email: e.target.value })} /></Field>
                  <Field label="Nombre"><input value={nm.display_name} onChange={(e) => setNm({ ...nm, display_name: e.target.value })} /></Field>
                  <Field label="Contraseña inicial" help="Compártela por un canal seguro; podrá cambiarla."><input type="password" autoComplete="new-password" value={nm.password} onChange={(e) => setNm({ ...nm, password: e.target.value })} /></Field>
                  <Field label="Rol"><Select value={nm.role} onChange={(v) => setNm({ ...nm, role: v })} options={ROLES} /></Field>
                  <div className="field"><span>&nbsp;</span><button className="primary" disabled={!nm.email || !nm.password} onClick={() => m.run(async () => { await api.post("/auth/household/members", nm); setNm({ email: "", display_name: "", password: "", role: "member" }); hh.reload(); }, "Miembro añadido.")}>Añadir</button></div>
                </div>
              </>
            )}
          </Card>
        </div>
      )}
    </Async>
  );
}

function Audit() {
  const { locale } = usePrefs();
  const a = useApi<{ id: number; action: string; at: string; entity: string | null; entity_id: number | null; ip: string | null; user_id: number | null; details: unknown }[]>("/auth/audit", { limit: 200 });
  return (
    <Card title="Registro de actividad (últimos 200 eventos)">
      <Async state={a}>
        {(rows) => (
          <Table rows={rows} rowKey={(r) => r.id} cols={[
            { key: "at", label: "Fecha", render: (r) => `${date(r.at, locale)} ${r.at.slice(11, 16)}` },
            { key: "action", label: "Acción", render: (r) => <code>{r.action}</code> },
            { key: "entity", label: "Objeto", render: (r) => (r.entity ? `${r.entity} #${r.entity_id ?? ""}` : "—") },
            { key: "user_id", label: "Usuario", render: (r) => r.user_id ?? "—" },
            { key: "ip", label: "IP", render: (r) => r.ip ?? "—" },
          ]} />
        )}
      </Async>
    </Card>
  );
}

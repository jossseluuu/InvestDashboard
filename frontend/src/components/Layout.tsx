import { ReactNode, useEffect, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { usePrefs } from "../lib/prefs";
import { useT } from "../lib/i18n";
import { useApi } from "../lib/hooks";
import type { Household } from "../lib/types";
import { setBaseCurrency } from "./ui";

const NAV: [string, [string, string, string][]][] = [
  ["Patrimonio", [
    ["/", "Resumen", "◎"], ["/accounts", "Cuentas", "▤"], ["/transactions", "Movimientos", "⇄"], ["/documents", "Documentos", "🗎"],
  ]],
  ["Inversión", [
    ["/performance", "Rentabilidad", "↗"], ["/analysis", "Análisis", "◫"], ["/income", "Ingresos pasivos", "€"],
    ["/calendar", "Calendario", "▦"], ["/market", "Mercado", "◷"],
  ]],
  ["Fiscalidad", [["/tax", "Fiscalidad", "§"]]],
  ["Finanzas personales", [["/budget", "Presupuesto", "◔"], ["/planning", "Planificación", "◇"]]],
  ["Datos", [
    ["/imports", "Importar", "⤓"], ["/integrations", "Conexiones", "⇌"], ["/alerts", "Alertas", "🔔"],
    ["/assistant", "Asistente", "✦"], ["/settings", "Ajustes", "⚙"],
  ]],
];

function Logo() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden>
      <rect x="2" y="2" width="20" height="20" rx="5" fill="var(--accent)" />
      <path d="M6 16l4-4 3 3 5-6" stroke="#fff" strokeWidth="2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function Layout({ children }: { children: ReactNode }) {
  const t = useT();
  const { user, logout } = useAuth();
  const prefs = usePrefs();
  const [open, setOpen] = useState(false);
  const loc = useLocation();
  const hh = useApi<Household>("/auth/household");
  const unread = useApi<unknown[]>("/alerts/events", { unread: 1 });

  useEffect(() => setOpen(false), [loc.pathname]);
  useEffect(() => {
    if (user) setBaseCurrency(user.household.base_currency);
  }, [user]);
  useEffect(() => {
    const id = window.setInterval(unread.reload, 120_000);
    return () => window.clearInterval(id);
  }, [unread.reload]);

  const members = hh.data?.members ?? [];
  const views: [string, string][] = [["household", t("Todo el hogar")], ["me", t("Solo mi parte")]];
  if (members.length > 1) for (const m of members) if (m.id !== user?.id) views.push([`user:${m.id}`, `${m.display_name}`]);
  const nUnread = unread.data?.length ?? 0;

  return (
    <div className="app">
      <aside className={`sidebar${open ? " open" : ""}`} aria-label="Navegación">
        <div className="brand"><Logo /> InvestDashboard</div>
        <nav className="nav">
          {NAV.map(([group, items]) => (
            <div key={group}>
              <div className="nav-group">{t(group)}</div>
              {items.map(([to, l, ic]) => (
                <NavLink key={to} to={to} end={to === "/"}>
                  <span aria-hidden style={{ width: 18, textAlign: "center" }}>{ic}</span> {t(l)}
                  {to === "/alerts" && nUnread > 0 && <span className="badge" style={{ marginLeft: "auto" }}>{nUnread}</span>}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
      </aside>
      <div className="main">
        <header className="topbar">
          <button className="menu-btn icon" onClick={() => setOpen((o) => !o)} aria-label="Menú">☰</button>
          <label className="row small" style={{ gap: 6 }}>
            <span className="muted">Vista</span>
            <select value={prefs.view} onChange={(e) => prefs.set({ view: e.target.value })} aria-label="Vista">
              {views.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <label className="row small" style={{ gap: 6 }}>
            <span className="muted">{t("Divisa")}</span>
            <select value={prefs.currency} onChange={(e) => prefs.set({ currency: e.target.value })} aria-label="Divisa de visualización">
              <option value="">{user?.household.base_currency ?? "EUR"} (base)</option>
              {["EUR", "USD", "GBP", "CHF", "JPY"].filter((c) => c !== user?.household.base_currency).map((c) => <option key={c}>{c}</option>)}
            </select>
          </label>
          <span className="spacer" />
          <button className="icon" onClick={() => prefs.set({ privacy: !prefs.privacy })} aria-pressed={prefs.privacy} title={t("Modo privado")}>
            {prefs.privacy ? "🙈" : "👁"} <span className="small">{t("Modo privado")}</span>
          </button>
          <select value={prefs.theme} onChange={(e) => prefs.set({ theme: e.target.value as "system" | "light" | "dark" })} aria-label={t("Tema")}>
            <option value="system">◐ Sistema</option>
            <option value="light">☀ Claro</option>
            <option value="dark">☾ Oscuro</option>
          </select>
          <select value={prefs.lang} onChange={(e) => prefs.set({ lang: e.target.value as "es" | "en" })} aria-label={t("Idioma")}>
            <option value="es">ES</option>
            <option value="en">EN</option>
          </select>
          <NavLink to="/alerts" className="btn icon" title={t("Alertas")} aria-label={`${t("Alertas")}: ${nUnread}`}>
            🔔{nUnread > 0 && <span className="badge">{nUnread}</span>}
          </NavLink>
          <span className="small muted" title={user?.email}>{user?.display_name}</span>
          <button className="small" onClick={logout}>{t("Salir")}</button>
        </header>
        <main className="content">{children}</main>
      </div>
    </div>
  );
}

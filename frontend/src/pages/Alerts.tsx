import { useState } from "react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { usePrefs } from "../lib/prefs";
import { date } from "../lib/format";
import { ALERT_KINDS, label } from "../lib/labels";
import { Async, Badge, Card, Empty, ErrorBox, Field, Notice, PageHeader, Select, Table } from "../components/ui";

interface Alert { id: number; kind: string; asset_id: number | null; asset_name: string | null; params: Record<string, number>; channels: string[]; cooldown_hours: number; active: boolean; last_triggered_at: string | null }
interface AlertEvent { id: number; title: string; message: string; created_at: string; read: boolean; kind?: string; severity?: string }

const PARAM: Record<string, [string, string] | null> = {
  price_above: ["threshold", "Precio"], price_below: ["threshold", "Precio"], change_pct: ["threshold", "Variación %"],
  net_worth_below: ["threshold", "Importe"], cash_below: ["threshold", "Importe"], maturity: ["days_before", "Días de antelación"],
  rebalance: ["band_pct", "Banda % (opcional)"], budget_exceeded: null,
};
const NEEDS_ASSET = new Set(["price_above", "price_below", "change_pct"]);
const CHANNELS: Record<string, string> = { in_app: "En la app", telegram: "Telegram", email: "Correo" };

export default function Alerts() {
  const t = useT();
  const { locale } = usePrefs();
  const alerts = useApi<Alert[]>("/alerts");
  const events = useApi<AlertEvent[]>("/alerts/events");
  const assets = useApi<{ id: number; name: string }[]>("/assets");
  const preview = useApi<{ text: string }>("/alerts/summary-preview");
  const [f, setF] = useState({ kind: "price_below", asset_id: "", value: "", cooldown_hours: "24", channels: ["in_app"] as string[] });
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const run = async (fn: () => Promise<unknown>, after?: string) => {
    setErr(null); setMsg(null);
    try { await fn(); alerts.reload(); events.reload(); if (after) setMsg(after); } catch (e) { setErr((e as Error).message); }
  };
  const add = () => run(async () => {
    const p = PARAM[f.kind];
    await api.post("/alerts", { kind: f.kind, asset_id: NEEDS_ASSET.has(f.kind) ? Number(f.asset_id) : undefined, params: p && f.value ? { [p[0]]: Number(f.value) } : {}, channels: f.channels, cooldown_hours: Number(f.cooldown_hours) });
    setF({ ...f, value: "" });
  });
  const p = PARAM[f.kind];

  return (
    <>
      <PageHeader title={t("Alertas")} sub="Avisos de precio, vencimientos, desviaciones de cartera, presupuesto y liquidez." actions={<>
        <button onClick={() => run(async () => { const r = await api.post<{ new_events: number }>("/alerts/evaluate"); setMsg(`${r.new_events} avisos nuevos.`); })}>Evaluar ahora</button>
        <button onClick={() => run(() => api.post("/alerts/events/read", {}), "Todo marcado como leído.")}>Marcar todo leído</button>
      </>} />
      <ErrorBox error={err} />
      {msg && <Notice kind="ok">{msg}</Notice>}
      <div className="grid cols-2">
        <Card title="Avisos recibidos">
          <Async state={events}>
            {(evs) => evs.length ? (
              <ul className="list-plain">
                {evs.map((e) => (
                  <li key={e.id} style={{ display: "block", opacity: e.read ? 0.65 : 1 }}>
                    <div className="row" style={{ justifyContent: "space-between" }}>
                      <b>{!e.read && "● "}{e.title}</b>
                      <span className="small muted">{date(e.created_at, locale)}</span>
                    </div>
                    <div className="small" style={{ whiteSpace: "pre-wrap" }}>{e.message}</div>
                    {!e.read && <button className="small ghost" onClick={() => run(() => api.post("/alerts/events/read", { ids: [e.id] }))}>Marcar leído</button>}
                  </li>
                ))}
              </ul>
            ) : <Empty>Sin avisos.</Empty>}
          </Async>
        </Card>
        <div className="stack">
          <Card title="Nueva alerta">
            <div className="form-grid">
              <Field label={t("Tipo")}><Select value={f.kind} onChange={(v) => setF({ ...f, kind: v, value: "" })} options={ALERT_KINDS} /></Field>
              {NEEDS_ASSET.has(f.kind) && <Field label={t("Activo")}><Select value={f.asset_id} onChange={(v) => setF({ ...f, asset_id: v })} options={(assets.data ?? []).map((a) => [a.id, a.name] as [number, string])} empty="—" /></Field>}
              {p && <Field label={p[1]}><input type="number" step="any" value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} /></Field>}
              <Field label="Repetir como mucho cada (horas)"><input type="number" value={f.cooldown_hours} onChange={(e) => setF({ ...f, cooldown_hours: e.target.value })} /></Field>
            </div>
            <div className="row" style={{ marginTop: 8 }}>
              {Object.entries(CHANNELS).map(([k, l]) => (
                <label key={k} className="inline-check"><input type="checkbox" checked={f.channels.includes(k)} onChange={(e) => setF({ ...f, channels: e.target.checked ? [...f.channels, k] : f.channels.filter((c) => c !== k) })} /> {l}</label>
              ))}
              <button className="primary" onClick={add} disabled={NEEDS_ASSET.has(f.kind) && !f.asset_id}>Crear</button>
            </div>
            <p className="small muted">Telegram y correo requieren configurar el servidor y tus datos de contacto en Ajustes.</p>
          </Card>
          <Card title="Alertas configuradas">
            <Async state={alerts}>
              {(as) => (
                <Table rows={as} rowKey={(a) => a.id} cols={[
                  { key: "kind", label: t("Tipo"), render: (a) => <>{label(ALERT_KINDS, a.kind)} {a.asset_name && <b>{a.asset_name}</b>} {Object.entries(a.params).map(([k, v]) => <Badge key={k}>{k}: {v}</Badge>)}</> },
                  { key: "channels", label: "Canales", render: (a) => a.channels.map((c) => CHANNELS[c] ?? c).join(", ") },
                  { key: "last", label: "Último disparo", render: (a) => date(a.last_triggered_at, locale) },
                  { key: "active", label: "Activa", render: (a) => <input type="checkbox" aria-label="Activa" checked={a.active} onChange={(e) => run(() => api.put(`/alerts/${a.id}`, { active: e.target.checked }))} /> },
                  { key: "x", label: "", render: (a) => <button className="small danger" onClick={() => run(() => api.del(`/alerts/${a.id}`))}>✕</button> },
                ]} empty="Sin alertas." />
              )}
            </Async>
          </Card>
          <Card title="Resumen semanal (vista previa)" tools={<button className="small" onClick={() => run(async () => { const r = await api.post<Record<string, unknown>>("/alerts/test", { channels: ["telegram", "email"] }); setMsg(`Prueba: ${JSON.stringify(r)}`); })}>Probar Telegram/correo</button>}>
            <pre className="small" style={{ whiteSpace: "pre-wrap", margin: 0 }}>{preview.data?.text ?? ""}</pre>
          </Card>
        </div>
      </div>
    </>
  );
}

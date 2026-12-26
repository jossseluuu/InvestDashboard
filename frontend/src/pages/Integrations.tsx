import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { usePrefs } from "../lib/prefs";
import { date } from "../lib/format";
import type { Account } from "../lib/types";
import { Async, Card, Empty, ErrorBox, Field, Modal, Notice, PageHeader, Select, Status, Table } from "../components/ui";

interface Provider { id: string; name: string; configured: boolean; note: string }
interface Institution { id: string; name: string; country?: string; bic?: string; logo?: string }
interface BankConn { id: number; provider: string; institution_id: string; institution_name: string | null; status: string; account_map: Record<string, number | null> | null; valid_until: string | null; last_sync_at: string | null; last_error: string | null }
interface ExConn { id: number; exchange: string; account_id: number; last_sync_at: string | null; last_error: string | null }
interface Discrepancy { asset: string; ledger: number; exchange: number; difference: number; hint: string }

function statusLevel(s: string) {
  return s === "linked" ? "good" : s === "pending" ? "warning" : "critical";
}
const STATUS_LABEL: Record<string, string> = { linked: "Conectado", pending: "Pendiente de autorizar", expired: "Caducado (renueva el consentimiento)", error: "Error" };

export default function Integrations() {
  const t = useT();
  const [params, setParams] = useSearchParams();
  const bankResult = params.get("bank");
  const cid = params.get("cid");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const syncPrices = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await api.post<Record<string, { price: number | null; stale: boolean }>>("/sync/prices");
      const n = Object.keys(r).length, stale = Object.values(r).filter((x) => x.stale).length;
      setMsg(`Precios actualizados: ${n - stale} de ${n}${stale ? ` (${stale} sin dato nuevo)` : ""}.`);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader title={t("Conexiones")} sub="Sincronización automática con bancos (PSD2), exchanges de criptomonedas y precios de mercado." actions={<button onClick={syncPrices} disabled={busy}>↻ Actualizar precios ahora</button>} />
      {bankResult && (
        <Notice kind={bankResult === "linked" ? "ok" : "error"}>
          {bankResult === "linked" ? "Banco autorizado. Asigna cada cuenta bancaria a una cuenta tuya y sincroniza." : "No se pudo completar la autorización del banco."}{" "}
          <button className="small" onClick={() => setParams({})}>Cerrar</button>
        </Notice>
      )}
      {msg && <Notice kind="ok">{msg}</Notice>}
      <ErrorBox error={err} />
      <div className="stack" style={{ gap: 14 }}>
        <Banks highlight={cid ? Number(cid) : null} />
        <Exchanges />
      </div>
    </>
  );
}

function Banks({ highlight }: { highlight: number | null }) {
  const { locale } = usePrefs();
  const providers = useApi<Provider[]>("/banking/providers");
  const conns = useApi<BankConn[]>("/banking/connections");
  const accounts = useApi<Account[]>("/accounts", { values: 0 });
  const [prov, setProv] = useState("");
  const [country, setCountry] = useState("ES");
  const [search, setSearch] = useState("");
  const inst = useApi<Institution[]>(prov ? "/banking/institutions" : null, { provider: prov, country });
  const [mapFor, setMapFor] = useState<BankConn | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [res, setRes] = useState<string | null>(null);
  useEffect(() => {
    if (!prov && providers.data) setProv(providers.data.find((p) => p.configured)?.id ?? "");
  }, [providers.data, prov]);
  useEffect(() => {
    if (highlight && conns.data) setMapFor(conns.data.find((c) => c.id === highlight && c.status === "linked") ?? null);
  }, [highlight, conns.data]);

  const connect = async (i: Institution) => {
    setErr(null);
    try {
      const r = await api.post<{ url: string }>("/banking/connect", { provider: prov, institution_id: i.id, institution_name: i.name, country });
      window.location.href = r.url;
    } catch (e) { setErr((e as Error).message); }
  };
  const sync = async (c: BankConn) => {
    setErr(null); setRes(null);
    try {
      const r = await api.post<Record<string, { created: number; skipped: number; opening_balance: string | null }>>(`/banking/connections/${c.id}/sync`);
      const v = Object.values(r);
      const created = v.reduce((s, x) => s + x.created, 0), skipped = v.reduce((s, x) => s + x.skipped, 0);
      const openings = v.filter((x) => x.opening_balance !== null).length;
      setRes(`Sincronizado: ${created} movimientos nuevos, ${skipped} ya existentes${openings ? `, ${openings} saldo(s) inicial(es) creados` : ""}.`);
      conns.reload();
    } catch (e) { setErr((e as Error).message); conns.reload(); }
  };
  const configured = (providers.data ?? []).filter((p) => p.configured);
  const filtered = (inst.data ?? []).filter((i) => i.name.toLowerCase().includes(search.toLowerCase())).slice(0, 60);

  return (
    <Card title="Bancos (PSD2)">
      <Async state={providers}>
        {(ps) => (
          <ul className="list-plain" style={{ marginBottom: 10 }}>
            {ps.map((p) => <li key={p.id}><Status level={p.configured ? "good" : "warning"}>{p.name}: {p.configured ? "configurado" : "sin credenciales"}</Status><span className="small muted">{p.note}</span></li>)}
          </ul>
        )}
      </Async>
      {!configured.length ? (
        <Notice kind="info">Para conectar bancos, el administrador debe registrar una aplicación en Enable Banking (u otro proveedor) y configurar sus claves en el archivo <code>.env</code> del servidor. Mientras tanto puedes importar extractos Norma 43 o CSV desde «Importar».</Notice>
      ) : (
        <div className="form-grid" style={{ marginBottom: 10 }}>
          <Field label="Proveedor"><Select value={prov} onChange={setProv} options={configured.map((p) => [p.id, p.name] as [string, string])} /></Field>
          <Field label="País"><input value={country} onChange={(e) => setCountry(e.target.value.toUpperCase())} maxLength={2} /></Field>
          <Field label="Buscar banco"><input value={search} onChange={(e) => setSearch(e.target.value)} /></Field>
        </div>
      )}
      <ErrorBox error={err || inst.error} />
      {res && <Notice kind="ok">{res}</Notice>}
      {prov && search && (
        <div className="row" style={{ marginBottom: 12 }}>
          {filtered.map((i) => <button key={i.id} className="small" onClick={() => connect(i)}>{i.name}</button>)}
          {!filtered.length && <span className="muted small">Sin resultados.</span>}
        </div>
      )}
      <Async state={conns}>
        {(cs) => cs.length ? (
          <Table rows={cs} rowKey={(c) => c.id} cols={[
            { key: "institution_name", label: "Banco", render: (c) => <>{c.institution_name ?? c.institution_id}<div className="small muted">{c.provider}</div></> },
            { key: "status", label: "Estado", render: (c) => <><Status level={statusLevel(c.status)}>{STATUS_LABEL[c.status] ?? c.status}</Status>{c.last_error && <div className="small neg">{c.last_error}</div>}</> },
            { key: "map", label: "Cuentas", render: (c) => { const m = c.account_map ?? {}; const n = Object.keys(m).length, mapped = Object.values(m).filter(Boolean).length; return `${mapped}/${n} asignadas`; } },
            { key: "valid_until", label: "Consentimiento hasta", render: (c) => date(c.valid_until, locale) },
            { key: "last_sync_at", label: "Última sincronización", render: (c) => date(c.last_sync_at, locale) },
            { key: "x", label: "", render: (c) => <span className="row">
              <button className="small" onClick={() => setMapFor(c)} disabled={c.status !== "linked"}>Asignar</button>
              <button className="small primary" onClick={() => sync(c)} disabled={c.status !== "linked"}>Sincronizar</button>
              <button className="small danger" onClick={async () => { if (window.confirm("¿Eliminar la conexión? Los movimientos ya importados se conservan.")) { await api.del(`/banking/connections/${c.id}`); conns.reload(); } }}>✕</button>
            </span> },
          ]} />
        ) : <Empty>Sin bancos conectados.</Empty>}
      </Async>
      <p className="small muted">La primera sincronización crea el saldo inicial a partir del saldo real que devuelve el banco; después solo se añaden movimientos nuevos (sin duplicar).</p>
      {mapFor && <MapAccounts conn={mapFor} accounts={accounts.data ?? []} onClose={() => setMapFor(null)} onSaved={() => { setMapFor(null); conns.reload(); }} />}
    </Card>
  );
}

function MapAccounts({ conn, accounts, onClose, onSaved }: { conn: BankConn; accounts: Account[]; onClose: () => void; onSaved: () => void }) {
  const [m, setM] = useState<Record<string, string>>(Object.fromEntries(Object.entries(conn.account_map ?? {}).map(([k, v]) => [k, v ? String(v) : ""])));
  const [err, setErr] = useState<string | null>(null);
  const save = async () => {
    try {
      await api.put(`/banking/connections/${conn.id}`, { account_map: Object.fromEntries(Object.entries(m).map(([k, v]) => [k, v ? Number(v) : null])) });
      onSaved();
    } catch (e) { setErr((e as Error).message); }
  };
  const opts = accounts.filter((a) => ["checking", "savings", "credit_card", "cash", "other"].includes(a.type)).map((a) => [a.id, a.name] as [number, string]);
  return (
    <Modal title={`Asignar cuentas — ${conn.institution_name ?? conn.institution_id}`} onClose={onClose} footer={<><button onClick={onClose}>Cancelar</button><button className="primary" onClick={save}>Guardar</button></>}>
      <ErrorBox error={err} />
      {Object.keys(m).length === 0 && <Empty>El banco no ha devuelto cuentas.</Empty>}
      {Object.keys(m).map((uid, i) => (
        <Field key={uid} label={`Cuenta bancaria ${i + 1} (${uid.slice(0, 8)}…)`}>
          <Select value={m[uid]} onChange={(v) => setM({ ...m, [uid]: v })} options={opts} empty="— No sincronizar —" />
        </Field>
      ))}
      <p className="small muted">Crea antes la cuenta en «Cuentas» si no existe.</p>
    </Modal>
  );
}

function Exchanges() {
  const { locale } = usePrefs();
  const ex = useApi<{ supported: string[]; connections: ExConn[] }>("/exchanges");
  const accounts = useApi<Account[]>("/accounts", { values: 0 });
  const [f, setF] = useState({ exchange: "", account_id: "", api_key: "", api_secret: "", passphrase: "" });
  const [err, setErr] = useState<string | null>(null);
  const [res, setRes] = useState<{ imported: number; openings: number; discrepancies: Discrepancy[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const accName = new Map((accounts.data ?? []).map((a) => [a.id, a.name]));
  const add = async () => {
    setErr(null); setBusy(true);
    try {
      await api.post("/exchanges", { ...f, account_id: Number(f.account_id) });
      setF({ exchange: "", account_id: "", api_key: "", api_secret: "", passphrase: "" });
      ex.reload();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const sync = async (c: ExConn) => {
    setErr(null); setRes(null); setBusy(true);
    try { setRes(await api.post(`/exchanges/${c.id}/sync`)); ex.reload(); } catch (e) { setErr((e as Error).message); ex.reload(); } finally { setBusy(false); }
  };
  return (
    <Card title="Exchanges de criptomonedas">
      <Notice kind="info">Usa claves API de <b>solo lectura</b> (sin permisos de trading ni retirada). Se guardan cifradas y nunca se devuelven al navegador.</Notice>
      <ErrorBox error={err} />
      <div className="form-grid">
        <Field label="Exchange"><Select value={f.exchange} onChange={(v) => setF({ ...f, exchange: v })} options={(ex.data?.supported ?? []).map((s) => [s, s] as [string, string])} empty="—" /></Field>
        <Field label="Cuenta destino"><Select value={f.account_id} onChange={(v) => setF({ ...f, account_id: v })} options={(accounts.data ?? []).filter((a) => a.type === "crypto_exchange").map((a) => [a.id, a.name] as [number, string])} empty="— cuenta tipo exchange —" /></Field>
        <Field label="API key"><input autoComplete="off" value={f.api_key} onChange={(e) => setF({ ...f, api_key: e.target.value })} /></Field>
        <Field label="API secret"><input type="password" autoComplete="off" value={f.api_secret} onChange={(e) => setF({ ...f, api_secret: e.target.value })} /></Field>
        <Field label="Passphrase (si aplica)"><input type="password" autoComplete="off" value={f.passphrase} onChange={(e) => setF({ ...f, passphrase: e.target.value })} /></Field>
        <div className="field"><span>&nbsp;</span><button className="primary" onClick={add} disabled={busy || !f.exchange || !f.account_id || !f.api_key || !f.api_secret}>Conectar y probar</button></div>
      </div>
      {res && (
        <div style={{ margin: "12px 0" }}>
          <Notice kind="ok">Sincronizado: {res.imported} operaciones importadas, {res.openings} saldos iniciales creados (marcados para revisar su coste).</Notice>
          {res.discrepancies.length > 0 && (
            <Notice>
              <b>Diferencias de saldo no explicadas</b> (no se han convertido en ventas para no inventar operaciones fiscales; revisa retiradas a monederos propios o ventas antiguas):
              <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>{res.discrepancies.map((d) => <li key={d.asset}>{d.asset}: libro {d.ledger} · exchange {d.exchange} · diferencia {d.difference}<div className="small muted">{d.hint}</div></li>)}</ul>
            </Notice>
          )}
        </div>
      )}
      <Async state={ex}>
        {(d) => d.connections.length ? (
          <Table rows={d.connections} rowKey={(c) => c.id} cols={[
            { key: "exchange", label: "Exchange" },
            { key: "account_id", label: "Cuenta", render: (c) => accName.get(c.account_id) ?? c.account_id },
            { key: "last_sync_at", label: "Última sincronización", render: (c) => <>{date(c.last_sync_at, locale)}{c.last_error && <div className="small neg">{c.last_error}</div>}</> },
            { key: "x", label: "", render: (c) => <span className="row">
              <button className="small primary" disabled={busy} onClick={() => sync(c)}>Sincronizar</button>
              <button className="small danger" onClick={async () => { if (window.confirm("¿Eliminar conexión y borrar sus claves?")) { await api.del(`/exchanges/${c.id}`); ex.reload(); } }}>✕</button>
            </span> },
          ]} />
        ) : <Empty>Sin exchanges conectados.</Empty>}
      </Async>
    </Card>
  );
}

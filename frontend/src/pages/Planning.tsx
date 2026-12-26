import { FormEvent, ReactNode, useEffect, useState } from "react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { usePrefs, useViewQuery } from "../lib/prefs";
import { date } from "../lib/format";
import { ASSET_CLASSES, label } from "../lib/labels";
import type { Goal } from "../lib/types";
import { Band, FanChart, MultiLine } from "../components/charts";
import { Async, Card, Disclaimer, Empty, ErrorBox, Field, KV, Modal, Money, Notice, PageHeader, Pct, Progress, Select, Stat, Status, Table, Tabs } from "../components/ui";

type Tab = "goals" | "rebalance" | "projection" | "fire" | "montecarlo" | "emergency" | "dca";
interface Defaults { net_worth: number; investable: number; monthly_expenses: number | null; monthly_savings: number | null; historical_volatility_pct: number | null }
interface ProjRow { year: number; value: number; real_value: number; contributed: number }

function NumField({ label: l, value, onChange, help, step = "any" }: { label: ReactNode; value: string; onChange: (v: string) => void; help?: string; step?: string }) {
  return <Field label={l} help={help}><input type="number" step={step} value={value} onChange={(e) => onChange(e.target.value)} /></Field>;
}

export default function Planning() {
  const t = useT();
  const [tab, setTab] = useState<Tab>("goals");
  const defaults = useApi<Defaults>("/planning/defaults");
  return (
    <>
      <PageHeader title={t("Planificación")} sub="Objetivos, cartera objetivo, proyecciones, independencia financiera y simulaciones." />
      <Tabs<Tab> value={tab} onChange={setTab} tabs={[["goals", t("Objetivos")], ["rebalance", t("Rebalanceo")], ["projection", t("Proyección")], ["fire", t("Independencia financiera")], ["montecarlo", t("Monte Carlo")], ["emergency", t("Fondo de emergencia")], ["dca", t("Aportaciones periódicas")]]} />
      {tab === "goals" && <Goals />}
      {tab === "rebalance" && <Rebalance />}
      {tab === "projection" && <Projection d={defaults.data} />}
      {tab === "fire" && <Fire d={defaults.data} />}
      {tab === "montecarlo" && <MonteCarlo d={defaults.data} />}
      {tab === "emergency" && <Emergency />}
      {tab === "dca" && <Dca />}
    </>
  );
}

function Goals() {
  const q = useViewQuery();
  const { locale } = usePrefs();
  const goals = useApi<Goal[]>("/planning/goals", q);
  const [edit, setEdit] = useState<Partial<Goal> | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!edit) return;
    setErr(null);
    const body = { name: edit.name, kind: edit.kind || "custom", target_amount: edit.target, target_date: edit.target_date || null, monthly_contribution: edit.monthly_contribution || null, notes: edit.notes || null };
    try {
      if (edit.id) await api.put(`/planning/goals/${edit.id}`, body);
      else await api.post("/planning/goals", body);
      setEdit(null);
      goals.reload();
    } catch (x) {
      setErr((x as Error).message);
    }
  };
  return (
    <Card title="Objetivos" tools={<button className="primary" onClick={() => setEdit({ kind: "custom" })}>+ Objetivo</button>}>
      <Async state={goals}>
        {(gs) => gs.length ? (
          <div className="grid cols-2">
            {gs.map((g) => (
              <div key={g.id} className="card">
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <h3>{g.name}</h3>
                  <span className="row"><button className="small" onClick={() => setEdit(g)}>Editar</button><button className="small danger" onClick={async () => { if (window.confirm("¿Eliminar objetivo?")) { await api.del(`/planning/goals/${g.id}`); goals.reload(); } }}>✕</button></span>
                </div>
                <div className="stat"><div className="value"><Money v={g.current} /> <span className="small muted">de <Money v={g.target} /></span></div></div>
                <Progress value={g.progress_pct} label={g.name} />
                <KV items={[
                  ["Progreso", <Pct key="p" v={g.progress_pct} decimals={1} />],
                  ["Fecha objetivo", date(g.target_date, locale)],
                  ["Meses restantes", g.months_left ?? "—"],
                  ["Aportación mensual necesaria", <Money key="m" v={g.monthly_needed} />],
                  ["Estado", <Status key="s" level={g.on_track ? "good" : "warning"}>{g.on_track ? "En camino" : "Por debajo del ritmo"}</Status>],
                ]} />
              </div>
            ))}
          </div>
        ) : <Empty>Define objetivos: fondo de emergencia, entrada de un piso, jubilación…</Empty>}
      </Async>
      {edit && (
        <Modal title={edit.id ? "Editar objetivo" : "Nuevo objetivo"} onClose={() => setEdit(null)}>
          <form className="stack" onSubmit={save}>
            <ErrorBox error={err} />
            <div className="form-grid">
              <Field label="Nombre"><input required value={edit.name ?? ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
              <NumField label="Importe objetivo" value={String(edit.target ?? "")} onChange={(v) => setEdit({ ...edit, target: Number(v) })} />
              <Field label="Fecha objetivo"><input type="date" value={edit.target_date ?? ""} onChange={(e) => setEdit({ ...edit, target_date: e.target.value })} /></Field>
              <NumField label="Aportación mensual prevista" value={String(edit.monthly_contribution ?? "")} onChange={(v) => setEdit({ ...edit, monthly_contribution: v ? Number(v) : null })} />
            </div>
            <Field label="Notas"><input value={edit.notes ?? ""} onChange={(e) => setEdit({ ...edit, notes: e.target.value })} /></Field>
            <p className="small muted">El progreso se mide contra tu patrimonio neto (o las cuentas/activos vinculados, si los hay).</p>
            <div className="row end"><button type="button" onClick={() => setEdit(null)}>Cancelar</button><button className="primary">Guardar</button></div>
          </form>
        </Modal>
      )}
    </Card>
  );
}

interface Target { key: string; target_pct: number; band_pct: number }
interface RebRow { key: string; current: number; current_pct: number; target_pct: number; target_value: number; diff: number; trade: number; out_of_band: boolean }

function Rebalance() {
  const targets = useApi<Target[]>("/planning/targets");
  const [rows, setRows] = useState<Target[]>([]);
  const [newMoney, setNewMoney] = useState("0");
  const [allowSell, setAllowSell] = useState(true);
  const reb = useApi<{ configured: boolean; needs_rebalance: boolean; rows: RebRow[]; note: string }>("/planning/rebalance", { new_money: newMoney || 0, allow_sell: allowSell ? 1 : 0 });
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (targets.data) setRows(targets.data.map((x) => ({ key: x.key, target_pct: x.target_pct, band_pct: x.band_pct }))); }, [targets.data]);
  const sum = rows.reduce((s, r) => s + (Number(r.target_pct) || 0), 0);
  const save = async () => {
    setErr(null);
    try {
      await api.put("/planning/targets", { dimension: "asset_class", targets: rows.filter((r) => r.key) });
      targets.reload();
      reb.reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <div className="grid cols-2">
      <Card title="Cartera objetivo por clase de activo" hint={<span className={Math.abs(sum - 100) > 0.01 ? "neg" : ""}>Suma {sum.toFixed(1)} %</span>}>
        <ErrorBox error={err} />
        <table>
          <thead><tr><th>Clase</th><th className="num">Objetivo %</th><th className="num">Banda ± %</th><th /></tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                <td><Select value={r.key} onChange={(v) => setRows(rows.map((x, j) => (j === i ? { ...x, key: v } : x)))} options={ASSET_CLASSES} empty="—" /></td>
                <td><input type="number" step="0.5" value={r.target_pct} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, target_pct: Number(e.target.value) } : x)))} /></td>
                <td><input type="number" step="0.5" value={r.band_pct} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, band_pct: Number(e.target.value) } : x)))} /></td>
                <td><button className="small danger" onClick={() => setRows(rows.filter((_, j) => j !== i))}>✕</button></td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="row" style={{ marginTop: 8 }}>
          <button onClick={() => setRows([...rows, { key: "", target_pct: 0, band_pct: 5 }])}>+ Fila</button>
          <button className="primary" onClick={save} disabled={Math.abs(sum - 100) > 0.01}>Guardar objetivo</button>
        </div>
      </Card>
      <Card title="Propuesta de rebalanceo">
        <div className="form-grid">
          <NumField label="Dinero nuevo a invertir" value={newMoney} onChange={setNewMoney} />
          <label className="inline-check"><input type="checkbox" checked={allowSell} onChange={(e) => setAllowSell(e.target.checked)} /> Permitir ventas</label>
        </div>
        <Async state={reb}>
          {(r) => !r.configured ? <Empty>Define primero la cartera objetivo.</Empty> : (
            <>
              <p>{r.needs_rebalance ? <Status level="warning">Alguna clase está fuera de su banda</Status> : <Status level="good">Dentro de las bandas</Status>}</p>
              <Table rows={r.rows} rowKey={(x) => x.key} cols={[
                { key: "key", label: "Clase", render: (x) => label(ASSET_CLASSES, x.key) },
                { key: "current_pct", label: "Actual", num: true, render: (x) => <Pct v={x.current_pct} decimals={1} /> },
                { key: "target_pct", label: "Objetivo", num: true, render: (x) => <Pct v={x.target_pct} decimals={1} /> },
                { key: "out_of_band", label: "", render: (x) => (x.out_of_band ? <Status level="warning">fuera</Status> : "") },
                { key: "trade", label: "Comprar / vender", num: true, render: (x) => <Money v={x.trade} colored /> },
              ]} />
              <Disclaimer>{r.note}</Disclaimer>
            </>
          )}
        </Async>
      </Card>
    </div>
  );
}

function Projection({ d }: { d?: Defaults }) {
  const [p, setP] = useState({ current: "", monthly: "", annual_return_pct: "5", years: "25", inflation_pct: "2", contribution_growth_pct: "0" });
  const [rows, setRows] = useState<ProjRow[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (d && !p.current) setP((o) => ({ ...o, current: String(Math.round(d.net_worth)), monthly: String(Math.max(0, Math.round(d.monthly_savings ?? 0))) })); }, [d, p.current]);
  const run = async () => {
    setErr(null);
    try { setRows(await api.post<ProjRow[]>("/planning/projection", Object.fromEntries(Object.entries(p).map(([k, v]) => [k, Number(v)])))); } catch (e) { setErr((e as Error).message); }
  };
  const set = (k: keyof typeof p) => (v: string) => setP({ ...p, [k]: v });
  return (
    <Card title="Proyección con interés compuesto">
      <div className="form-grid">
        <NumField label="Capital actual" value={p.current} onChange={set("current")} />
        <NumField label="Aportación mensual" value={p.monthly} onChange={set("monthly")} />
        <NumField label="Rentabilidad anual esperada %" value={p.annual_return_pct} onChange={set("annual_return_pct")} />
        <NumField label="Años" value={p.years} onChange={set("years")} step="1" />
        <NumField label="Inflación %" value={p.inflation_pct} onChange={set("inflation_pct")} />
        <NumField label="Crecimiento anual de la aportación %" value={p.contribution_growth_pct} onChange={set("contribution_growth_pct")} />
        <div className="field"><span>&nbsp;</span><button className="primary" onClick={run}>Calcular</button></div>
      </div>
      <ErrorBox error={err} />
      {rows && (
        <>
          <div className="grid cols-3" style={{ margin: "12px 0" }}>
            <Stat label={`Valor en el año ${rows[rows.length - 1].year}`} value={<Money v={rows[rows.length - 1].value} />} />
            <Stat label="En euros de hoy" value={<Money v={rows[rows.length - 1].real_value} />} />
            <Stat label="Total aportado" value={<Money v={rows[rows.length - 1].contributed} />} />
          </div>
          <MultiLine labels={rows.map((r) => `Año ${r.year}`)} series={[{ name: "Valor nominal", values: rows.map((r) => r.value) }, { name: "Valor real (euros de hoy)", values: rows.map((r) => r.real_value), dashed: true }, { name: "Aportado", values: rows.map((r) => r.contributed) }]} />
        </>
      )}
    </Card>
  );
}

function Fire({ d }: { d?: Defaults }) {
  const [p, setP] = useState({ annual_expenses: "", current: "", monthly_saving: "", annual_return_pct: "6", swr_pct: "4", inflation_pct: "2" });
  const [res, setRes] = useState<{ fi_number: number; years_to_fi: number | null; reached: boolean; progress_pct: number; coast_fi_now: boolean; lean_fi_number: number; fat_fi_number: number; real_return_pct: number; projection: ProjRow[] } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (d && !p.current) setP((o) => ({ ...o, current: String(Math.round(d.investable)), monthly_saving: String(Math.max(0, Math.round(d.monthly_savings ?? 0))), annual_expenses: String(Math.round((d.monthly_expenses ?? 2000) * 12)) }));
  }, [d, p.current]);
  const set = (k: keyof typeof p) => (v: string) => setP({ ...p, [k]: v });
  const run = async () => {
    setErr(null);
    try { setRes(await api.post("/planning/fire", Object.fromEntries(Object.entries(p).map(([k, v]) => [k, Number(v)])))); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <Card title="Independencia financiera (FIRE)">
      <div className="form-grid">
        <NumField label="Gasto anual" value={p.annual_expenses} onChange={set("annual_expenses")} />
        <NumField label="Patrimonio invertible actual" value={p.current} onChange={set("current")} help="Por defecto, activos totales (sin restar deudas)." />
        <NumField label="Ahorro mensual" value={p.monthly_saving} onChange={set("monthly_saving")} />
        <NumField label="Rentabilidad anual esperada %" value={p.annual_return_pct} onChange={set("annual_return_pct")} />
        <NumField label="Tasa de retirada segura %" value={p.swr_pct} onChange={set("swr_pct")} />
        <NumField label="Inflación %" value={p.inflation_pct} onChange={set("inflation_pct")} />
        <div className="field"><span>&nbsp;</span><button className="primary" onClick={run}>Calcular</button></div>
      </div>
      <ErrorBox error={err} />
      {res && (
        <>
          <div className="grid cols-4" style={{ margin: "12px 0" }}>
            <Stat label="Cifra FI" value={<Money v={res.fi_number} />} delta={<span className="muted">Lean <Money v={res.lean_fi_number} compact /> · Fat <Money v={res.fat_fi_number} compact /></span>} />
            <Stat label="Progreso" value={<Pct v={res.progress_pct} decimals={1} />} />
            <Stat label="Años hasta FI" value={res.years_to_fi !== null ? res.years_to_fi.toFixed(1) : "No se alcanza"} delta={<span className="muted">rentabilidad real <Pct v={res.real_return_pct} /></span>} />
            <Stat label="Coast FI" value={res.coast_fi_now ? <Status level="good">Ya alcanzado</Status> : <Status level="warning">Aún no</Status>} delta={<span className="muted">sin aportar más, llegarías en 30 años</span>} />
          </div>
          <MultiLine labels={res.projection.map((r) => `Año ${r.year}`)} series={[{ name: "Valor real (euros de hoy)", values: res.projection.map((r) => r.real_value) }, { name: "Cifra FI", values: res.projection.map(() => res.fi_number), dashed: true }]} />
        </>
      )}
      <Disclaimer>Simplificación: retirada constante en términos reales; no incluye impuestos sobre los rescates ni pensión pública.</Disclaimer>
    </Card>
  );
}

function MonteCarlo({ d }: { d?: Defaults }) {
  const [p, setP] = useState({ current: "", monthly: "", years: "25", mean_return_pct: "6", volatility_pct: "15", n_sims: "3000", goal: "", inflation_pct: "2", withdrawal_monthly: "0" });
  const [res, setRes] = useState<{ bands: Band[]; n_sims: number; final_median: number; probability_depleted: number; goal_probability?: number } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (d && !p.current) setP((o) => ({ ...o, current: String(Math.round(d.investable)), monthly: String(Math.max(0, Math.round(d.monthly_savings ?? 0))), volatility_pct: d.historical_volatility_pct ? d.historical_volatility_pct.toFixed(1) : o.volatility_pct }));
  }, [d, p.current]);
  const set = (k: keyof typeof p) => (v: string) => setP({ ...p, [k]: v });
  const run = async () => {
    setErr(null);
    setBusy(true);
    try { setRes(await api.post("/planning/montecarlo", { ...Object.fromEntries(Object.entries(p).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)])), seed: 42 })); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Card title="Simulación Monte Carlo">
      <div className="form-grid">
        <NumField label="Capital inicial" value={p.current} onChange={set("current")} />
        <NumField label="Aportación mensual" value={p.monthly} onChange={set("monthly")} />
        <NumField label="Retirada mensual" value={p.withdrawal_monthly} onChange={set("withdrawal_monthly")} />
        <NumField label="Años" value={p.years} onChange={set("years")} step="1" />
        <NumField label="Rentabilidad media %" value={p.mean_return_pct} onChange={set("mean_return_pct")} />
        <NumField label="Volatilidad anual %" value={p.volatility_pct} onChange={set("volatility_pct")} help="Por defecto, la histórica de tu cartera." />
        <NumField label="Inflación %" value={p.inflation_pct} onChange={set("inflation_pct")} />
        <NumField label="Objetivo (opcional)" value={p.goal} onChange={set("goal")} />
        <NumField label="Simulaciones" value={p.n_sims} onChange={set("n_sims")} step="100" />
        <div className="field"><span>&nbsp;</span><button className="primary" onClick={run} disabled={busy}>{busy ? "Simulando…" : "Simular"}</button></div>
      </div>
      <ErrorBox error={err} />
      {res && (
        <>
          <div className="grid cols-3" style={{ margin: "12px 0" }}>
            <Stat label="Mediana final" value={<Money v={res.final_median} />} />
            {res.goal_probability !== undefined && <Stat label="Probabilidad de alcanzar el objetivo" value={<Pct v={res.goal_probability} decimals={0} />} />}
            <Stat label="Probabilidad de agotar el capital" value={<Pct v={res.probability_depleted} decimals={1} />} />
          </div>
          <FanChart bands={res.bands} goal={p.goal ? Number(p.goal) : null} />
          <Disclaimer>{res.n_sims} trayectorias con rentabilidades mensuales lognormales independientes. Los mercados reales tienen colas más gruesas: interpreta los percentiles extremos con prudencia.</Disclaimer>
        </>
      )}
    </Card>
  );
}

function Emergency() {
  const q = useViewQuery();
  const [months, setMonths] = useState("");
  const [exp, setExp] = useState("");
  const e = useApi<{ months_covered: number | null; target_months: number; target_amount: number; gap: number; status: string | null; immediate: number; near_cash: number; monthly_expenses: number }>("/planning/emergency", { ...q, target_months: months || undefined, monthly_expenses: exp || undefined });
  const [msg, setMsg] = useState<string | null>(null);
  const save = async () => {
    await api.put("/planning/settings", { ...(months ? { emergency_months: Number(months) } : {}), ...(exp ? { monthly_expenses: Number(exp) } : {}) });
    setMsg("Guardado como valor por defecto del hogar.");
  };
  return (
    <Card title="Fondo de emergencia">
      <div className="form-grid">
        <NumField label="Meses objetivo" value={months} onChange={setMonths} help="Por defecto 6." />
        <NumField label="Gasto mensual" value={exp} onChange={setExp} help="Vacío = media real de los últimos 6 meses." />
        <div className="field"><span>&nbsp;</span><button onClick={save} disabled={!months && !exp}>Guardar por defecto</button></div>
      </div>
      {msg && <Notice kind="ok">{msg}</Notice>}
      <Async state={e}>
        {(x) => (
          <div className="grid cols-3" style={{ marginTop: 12 }}>
            <Stat label="Meses cubiertos" value={x.months_covered !== null ? x.months_covered.toFixed(1) : "—"} delta={x.status === "ok" ? <Status level="good">Suficiente</Status> : x.status === "low" ? <Status level="warning">Bajo</Status> : x.status === "critical" ? <Status level="critical">Insuficiente</Status> : <span className="muted">Sin datos de gasto</span>} />
            <Stat label="Disponible" value={<Money v={x.immediate + x.near_cash} />} delta={<span className="muted">inmediato <Money v={x.immediate} /> · en días <Money v={x.near_cash} /></span>} />
            <Stat label="Objetivo" value={<Money v={x.target_amount} />} delta={x.gap > 0 ? <span>faltan <Money v={x.gap} /></span> : undefined} />
          </div>
        )}
      </Async>
    </Card>
  );
}

interface DcaRow { id: number; asset_id: number | null; asset_name: string | null; account_id: number | null; amount: number; currency: string; frequency: string; day: number; start_date: string; end_date: string | null; active: boolean; expected_count: number; expected_amount: number; actual_count: number; actual_amount: number; next_date: string | null; notes: string | null }
const FREQ: Record<string, string> = { weekly: "Semanal", monthly: "Mensual", quarterly: "Trimestral", yearly: "Anual" };

function Dca() {
  const { locale } = usePrefs();
  const rows = useApi<DcaRow[]>("/planning/dca");
  const assets = useApi<{ id: number; name: string; account_id: number }[]>("/assets");
  const [f, setF] = useState({ asset_id: "", amount: "", frequency: "monthly", day: "1", start_date: new Date().toISOString().slice(0, 10) });
  const [err, setErr] = useState<string | null>(null);
  const add = async () => {
    setErr(null);
    const a = (assets.data ?? []).find((x) => String(x.id) === f.asset_id);
    try {
      await api.post("/planning/dca", { ...f, asset_id: a?.id, account_id: a?.account_id, day: Number(f.day) });
      rows.reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <Card title="Aportaciones periódicas (DCA)" hint="Seguimiento: lo previsto frente a lo realmente comprado.">
      <ErrorBox error={err} />
      <div className="form-grid">
        <Field label="Activo"><Select value={f.asset_id} onChange={(v) => setF({ ...f, asset_id: v })} options={(assets.data ?? []).map((a) => [a.id, a.name] as [number, string])} empty="—" /></Field>
        <NumField label="Importe" value={f.amount} onChange={(v) => setF({ ...f, amount: v })} />
        <Field label="Frecuencia"><Select value={f.frequency} onChange={(v) => setF({ ...f, frequency: v })} options={FREQ} /></Field>
        <NumField label="Día" value={f.day} onChange={(v) => setF({ ...f, day: v })} step="1" />
        <Field label="Desde"><input type="date" value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} /></Field>
        <div className="field"><span>&nbsp;</span><button className="primary" onClick={add} disabled={!f.amount}>Añadir</button></div>
      </div>
      <Async state={rows}>
        {(rs) => (
          <Table rows={rs} rowKey={(r) => r.id} cols={[
            { key: "asset_name", label: "Activo", render: (r) => r.asset_name ?? "—" },
            { key: "amount", label: "Importe", num: true, render: (r) => <><Money v={r.amount} ccy={r.currency} /> <span className="small muted">{FREQ[r.frequency]}</span></> },
            { key: "expected_amount", label: "Previsto", num: true, render: (r) => <>{r.expected_count} · <Money v={r.expected_amount} ccy={r.currency} /></> },
            { key: "actual_amount", label: "Realizado", num: true, render: (r) => <>{r.actual_count} · <Money v={r.actual_amount} ccy={r.currency} /></> },
            { key: "next_date", label: "Próxima", render: (r) => date(r.next_date, locale) },
            { key: "active", label: "Activa", render: (r) => <input type="checkbox" checked={r.active} onChange={async (e) => { await api.put(`/planning/dca/${r.id}`, { active: e.target.checked }); rows.reload(); }} aria-label="Activa" /> },
            { key: "x", label: "", render: (r) => <button className="small danger" onClick={async () => { await api.del(`/planning/dca/${r.id}`); rows.reload(); }}>✕</button> },
          ]} empty="Sin aportaciones periódicas." />
        )}
      </Async>
    </Card>
  );
}

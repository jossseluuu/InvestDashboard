import { useState } from "react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { usePrefs } from "../lib/prefs";
import { date } from "../lib/format";
import type { Account, Category } from "../lib/types";
import { BarSeries, RankedBars } from "../components/charts";
import { Async, Card, Empty, ErrorBox, Field, Money, Notice, PageHeader, Pct, Progress, Select, Stat, Status, Table, Tabs } from "../components/ui";

interface Cashflow { avg_monthly_expense: number; avg_monthly_income: number; by_category: Record<string, number>; months: { month: string; income: number; expense: number; savings: number; savings_rate_pct: number | null; by_category: Record<string, number> }[] }
interface BudgetItem { budget: number; budget_id: number; category: string; category_id: number; exceeded: boolean; icon: string | null; month_specific: boolean; pct: number; remaining: number; spent: number }
interface Rule { id: number; pattern: string; category_id: number; priority: number }
interface Sugg { out: { id: number; date: string; account_id: number; description: string | null }; in: { id: number; date: string; account_id: number; description: string | null }; amount: number; currency: string }

type Tab = "cashflow" | "budgets" | "categories" | "transfers";

export default function Budget() {
  const t = useT();
  const [tab, setTab] = useState<Tab>("cashflow");
  return (
    <>
      <PageHeader title={t("Presupuesto")} sub="Ingresos y gastos del día a día, presupuestos por categoría y tasa de ahorro." />
      <Tabs<Tab> value={tab} onChange={setTab} tabs={[["cashflow", "Flujo de caja"], ["budgets", "Presupuestos"], ["categories", "Categorías y reglas"], ["transfers", "Traspasos entre tus cuentas"]]} />
      {tab === "cashflow" && <CashflowTab />}
      {tab === "budgets" && <Budgets />}
      {tab === "categories" && <Categories />}
      {tab === "transfers" && <Transfers />}
    </>
  );
}

function CashflowTab() {
  const t = useT();
  const [from, setFrom] = useState(() => new Date(Date.now() - 365 * 864e5).toISOString().slice(0, 10));
  const [to, setTo] = useState(() => new Date().toISOString().slice(0, 10));
  const cf = useApi<Cashflow>("/budget/cashflow", { from, to });
  return (
    <div className="stack" style={{ gap: 14 }}>
      <Card><div className="form-grid">
        <Field label="Desde"><input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
        <Field label="Hasta"><input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></Field>
      </div></Card>
      <Async state={cf}>
        {(c) => {
          const inc = c.months.reduce((s, m) => s + m.income, 0), exp = c.months.reduce((s, m) => s + m.expense, 0);
          const expenses = Object.fromEntries(Object.entries(c.by_category).filter(([, v]) => v < 0).map(([k, v]) => [k, -v]));
          return (
            <>
              <div className="grid cols-4">
                <Stat label={t("Ingresos")} value={<Money v={inc} />} delta={<span className="muted">media <Money v={c.avg_monthly_income} />/mes</span>} />
                <Stat label={t("Gastos")} value={<Money v={exp} />} delta={<span className="muted">media <Money v={c.avg_monthly_expense} />/mes</span>} />
                <Stat label="Ahorro" value={<Money v={inc - exp} colored />} />
                <Stat label={t("Tasa de ahorro")} value={<Pct v={inc ? ((inc - exp) / inc) * 100 : null} decimals={1} />} />
              </div>
              <Card title="Ingresos y gastos por mes">
                {c.months.length ? <BarSeries labels={c.months.map((m) => m.month)} series={[{ name: t("Ingresos"), values: c.months.map((m) => m.income) }, { name: t("Gastos"), values: c.months.map((m) => m.expense) }]} /> : <Empty />}
              </Card>
              <div className="grid cols-2">
                <Card title="Ahorro neto por mes">
                  {c.months.length ? <BarSeries signedColors labels={c.months.map((m) => m.month)} series={[{ name: "Ahorro", values: c.months.map((m) => m.savings) }]} height={200} /> : <Empty />}
                </Card>
                <Card title="Gasto por categoría"><RankedBars items={expenses} max={12} /></Card>
              </div>
              <p className="small muted">Solo cuentan los movimientos de tipo Ingreso/Gasto (y retiradas/depósitos categorizados). Los traspasos entre tus cuentas y las operaciones de inversión no son gasto.</p>
            </>
          );
        }}
      </Async>
    </div>
  );
}

function Budgets() {
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const b = useApi<{ month: string; items: BudgetItem[] }>("/budget/budgets", { month });
  const cats = useApi<Category[]>("/budget/categories");
  const [f, setF] = useState({ category_id: "", amount: "", only_month: false });
  const [err, setErr] = useState<string | null>(null);
  const save = async (category_id: number | string, amount: string | number, only_month: boolean) => {
    setErr(null);
    try {
      await api.put("/budget/budgets", { category_id: Number(category_id), amount, month: only_month ? month : null });
      b.reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <Card title="Presupuestos del mes" tools={<input type="month" value={month} onChange={(e) => setMonth(e.target.value)} aria-label="Mes" />}>
      <ErrorBox error={err} />
      <div className="form-grid" style={{ marginBottom: 12 }}>
        <Field label="Categoría"><Select value={f.category_id} onChange={(v) => setF({ ...f, category_id: v })} options={(cats.data ?? []).filter((c) => c.kind === "expense").map((c) => [c.id, `${c.icon ?? ""} ${c.name}`] as [number, string])} empty="—" /></Field>
        <Field label="Importe mensual"><input type="number" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
        <div className="field"><span>&nbsp;</span><label className="inline-check"><input type="checkbox" checked={f.only_month} onChange={(e) => setF({ ...f, only_month: e.target.checked })} /> Solo este mes</label></div>
        <div className="field"><span>&nbsp;</span><button className="primary" disabled={!f.category_id || !f.amount} onClick={() => save(f.category_id, f.amount, f.only_month)}>Guardar</button></div>
      </div>
      <Async state={b}>
        {(d) => d.items.length ? (
          <ul className="list-plain">
            {d.items.map((i) => (
              <li key={i.category_id} style={{ display: "block" }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <b>{i.icon} {i.category}{i.month_specific && <span className="small muted"> (solo este mes)</span>}</b>
                  <span className="row small">
                    <Money v={i.spent} /> / <Money v={i.budget} />
                    {i.exceeded ? <Status level="critical">superado en <Money v={-i.remaining} /></Status> : i.pct > 85 ? <Status level="warning">quedan <Money v={i.remaining} /></Status> : <Status level="good">quedan <Money v={i.remaining} /></Status>}
                    <button className="small danger" onClick={() => save(i.category_id, 0, i.month_specific)} aria-label="Quitar">✕</button>
                  </span>
                </div>
                <Progress value={i.pct} label={i.category} />
              </li>
            ))}
          </ul>
        ) : <Empty>Sin presupuestos. Añade uno arriba.</Empty>}
      </Async>
    </Card>
  );
}

function Categories() {
  const cats = useApi<Category[]>("/budget/categories");
  const rules = useApi<Rule[]>("/budget/rules");
  const [c, setC] = useState({ name: "", kind: "expense", icon: "" });
  const [r, setR] = useState({ pattern: "", category_id: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>) => {
    setErr(null);
    try { await fn(); cats.reload(); rules.reload(); } catch (e) { setErr((e as Error).message); }
  };
  const catName = new Map((cats.data ?? []).map((x) => [x.id, `${x.icon ?? ""} ${x.name}`]));
  return (
    <div className="grid cols-2">
      <Card title="Categorías">
        <ErrorBox error={err} />
        <div className="form-grid">
          <Field label="Nombre"><input value={c.name} onChange={(e) => setC({ ...c, name: e.target.value })} /></Field>
          <Field label="Tipo"><Select value={c.kind} onChange={(v) => setC({ ...c, kind: v })} options={{ expense: "Gasto", income: "Ingreso", transfer: "Traspaso" }} /></Field>
          <Field label="Icono"><input value={c.icon} onChange={(e) => setC({ ...c, icon: e.target.value })} maxLength={4} /></Field>
          <div className="field"><span>&nbsp;</span><button className="primary" disabled={!c.name} onClick={() => run(async () => { await api.post("/budget/categories", c); setC({ name: "", kind: "expense", icon: "" }); })}>Añadir</button></div>
        </div>
        <Async state={cats}>
          {(list) => (
            <Table rows={list} rowKey={(x) => x.id} cols={[
              { key: "name", label: "Nombre", sort: (x) => x.name, render: (x) => `${x.icon ?? ""} ${x.name}` },
              { key: "kind", label: "Tipo", render: (x) => ({ expense: "Gasto", income: "Ingreso", transfer: "Traspaso" } as Record<string, string>)[x.kind] ?? x.kind },
              { key: "x", label: "", render: (x) => <button className="small danger" onClick={() => window.confirm(`¿Eliminar «${x.name}»?`) && run(() => api.del(`/budget/categories/${x.id}`))}>✕</button> },
            ]} />
          )}
        </Async>
      </Card>
      <Card title="Reglas de categorización automática" tools={<button className="small" onClick={() => run(async () => { const res = await api.post<{ updated: number }>("/budget/recategorize"); setMsg(`${res.updated} movimientos categorizados.`); })}>Aplicar a movimientos sin categoría</button>}>
        {msg && <Notice kind="ok">{msg}</Notice>}
        <div className="form-grid">
          <Field label="Si la descripción contiene" help="Sin distinguir mayúsculas."><input value={r.pattern} onChange={(e) => setR({ ...r, pattern: e.target.value })} /></Field>
          <Field label="Categoría"><Select value={r.category_id} onChange={(v) => setR({ ...r, category_id: v })} options={(cats.data ?? []).map((x) => [x.id, `${x.icon ?? ""} ${x.name}`] as [number, string])} empty="—" /></Field>
          <div className="field"><span>&nbsp;</span><button className="primary" disabled={!r.pattern || !r.category_id} onClick={() => run(async () => { await api.post("/budget/rules", { ...r, category_id: Number(r.category_id) }); setR({ pattern: "", category_id: "" }); })}>Añadir</button></div>
        </div>
        <Async state={rules}>
          {(list) => (
            <Table rows={list} rowKey={(x) => x.id} cols={[
              { key: "pattern", label: "Texto", render: (x) => <code>{x.pattern}</code> },
              { key: "category_id", label: "Categoría", render: (x) => catName.get(x.category_id) ?? x.category_id },
              { key: "x", label: "", render: (x) => <button className="small danger" onClick={() => run(() => api.del(`/budget/rules/${x.id}`))}>✕</button> },
            ]} />
          )}
        </Async>
      </Card>
    </div>
  );
}

function Transfers() {
  const { locale } = usePrefs();
  const s = useApi<Sugg[]>("/budget/transfer-suggestions", { days: 4 });
  const accounts = useApi<Account[]>("/accounts", { values: 0 });
  const [err, setErr] = useState<string | null>(null);
  const accName = new Map((accounts.data ?? []).map((a) => [a.id, a.name]));
  const link = async (pairs: Sugg[]) => {
    setErr(null);
    try {
      await api.post("/budget/link-transfer", { pairs: pairs.map((p) => ({ out_id: p.out.id, in_id: p.in.id })) });
      s.reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <Card title="Posibles traspasos entre tus propias cuentas" hint="Una salida y una entrada del mismo importe en pocos días. Enlazarlas evita contarlas como gasto e ingreso." tools={s.data && s.data.length > 1 ? <button className="primary" onClick={() => link(s.data!)}>Enlazar todos</button> : undefined}>
      <ErrorBox error={err} />
      <Async state={s}>
        {(list) => (
          <Table rows={list} rowKey={(p) => `${p.out.id}-${p.in.id}`} cols={[
            { key: "amount", label: "Importe", num: true, render: (p) => <Money v={p.amount} ccy={p.currency} /> },
            { key: "out", label: "Sale de", render: (p) => <>{accName.get(p.out.account_id)}<div className="small muted">{date(p.out.date, locale)} · {p.out.description}</div></> },
            { key: "in", label: "Entra en", render: (p) => <>{accName.get(p.in.account_id)}<div className="small muted">{date(p.in.date, locale)} · {p.in.description}</div></> },
            { key: "x", label: "", render: (p) => <button className="small" onClick={() => link([p])}>Enlazar como traspaso</button> },
          ]} empty="No se han encontrado posibles traspasos sin enlazar." />
        )}
      </Async>
    </Card>
  );
}

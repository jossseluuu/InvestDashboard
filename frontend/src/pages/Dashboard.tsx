import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { download } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { useViewQuery, usePrefs } from "../lib/prefs";
import { date } from "../lib/format";
import { ASSET_CLASSES, ASSET_KINDS, EVENT_TYPES, label } from "../lib/labels";
import type { Dashboard as D, Holding, Performance } from "../lib/types";
import { AreaChart, RankedBars, SegmentedBar } from "../components/charts";
import { Async, Badge, Card, Col, Empty, ErrorBox, Money, Notice, PageHeader, Pct, Progress, Seg, Stat, Status, Table } from "../components/ui";

const RANGES: [string, string][] = [["3M", "3M"], ["1Y", "1A"], ["3Y", "3A"], ["MAX", "Todo"]];

export function holdingCols(t: (s: string) => string): Col<Holding>[] {
  return [
    { key: "name", label: t("Nombre"), sort: (r) => r.name, render: (r) => (
      <span>
        <Link to={`/assets/${r.asset_id}`}>{r.name}</Link>
        {r.symbol && <span className="muted small"> · {r.symbol}</span>}
        {r.needs_review && <> <Badge title="Revisa coste o cantidad">revisar</Badge></>}
        {r.status === "stale" && <> <Badge title="Precio desactualizado">precio antiguo</Badge></>}
        <div className="small muted">{label(ASSET_KINDS, r.kind)} · {r.account_name}</div>
      </span>
    ) },
    { key: "quantity", label: t("Cantidad"), num: true, sort: (r) => r.quantity, render: (r) => (r.quantity ? r.quantity.toLocaleString(undefined, { maximumFractionDigits: 6 }) : "—") },
    { key: "price", label: t("Precio"), num: true, render: (r) => (r.price !== null ? <Money v={r.price} ccy={r.price_currency} /> : "—") },
    { key: "value_base", label: t("Valor"), num: true, sort: (r) => r.value_base, render: (r) => <Money v={r.value_base} /> },
    { key: "cost_base", label: t("Coste"), num: true, sort: (r) => r.cost_base, render: (r) => (r.cost_known ? <Money v={r.cost_base} /> : <span className="muted small">sin coste</span>) },
    { key: "unrealized_base", label: t("Plusvalía latente"), num: true, sort: (r) => r.unrealized_base, render: (r) => (r.cost_known ? <><Money v={r.unrealized_base} colored /> <div className="small"><Pct v={r.unrealized_pct} signed colored /></div></> : "—") },
    { key: "income_base", label: "Rentas cobradas", num: true, sort: (r) => r.income_base, render: (r) => <Money v={r.income_base} /> },
    { key: "xirr_pct", label: "TIR anual", num: true, sort: (r) => r.xirr_pct, render: (r) => <Pct v={r.xirr_pct} signed colored /> },
  ];
}

export default function Dashboard() {
  const t = useT();
  const q = useViewQuery();
  const { locale } = usePrefs();
  const nav = useNavigate();
  const dash = useApi<D>("/dashboard", q);
  const perf = useApi<Performance>("/performance");
  const [range, setRange] = useState("1Y");
  const [pdfErr, setPdfErr] = useState<string | null>(null);

  const series = (() => {
    const nw = perf.data?.net_worth ?? [];
    if (!nw.length) return [];
    const end = new Date(nw[nw.length - 1].date);
    const months = { "3M": 3, "1Y": 12, "3Y": 36, MAX: 1200 }[range] ?? 12;
    const from = new Date(end);
    from.setMonth(from.getMonth() - months);
    const iso = from.toISOString().slice(0, 10);
    return nw.filter((p) => p.date >= iso).map((p) => ({ date: p.date, value: p.net_worth }));
  })();

  const pdf = async (period: "month" | "year") => {
    setPdfErr(null);
    try {
      await download("/reports/wealth.pdf", { period, view: q.view === "me" ? "me" : undefined }, { open: true });
    } catch (e) {
      setPdfErr((e as Error).message);
    }
  };

  return (
    <>
      <PageHeader
        title={t("Resumen")}
        sub={dash.data ? `Datos a ${date(dash.data.summary.date, locale)} · ${dash.data.summary.base}` : undefined}
        actions={<>
          <button onClick={() => pdf("month")}>📄 Informe mensual (PDF)</button>
          <button onClick={() => pdf("year")}>📄 Informe anual (PDF)</button>
        </>}
      />
      <ErrorBox error={pdfErr} />
      <Async state={dash}>
        {(d) => {
          const s = d.summary;
          if (!d.holdings.length && !d.cash.length)
            return (
              <Card>
                <Empty>
                  <p><b>Empieza añadiendo tus cuentas</b>: corriente, remunerada, bróker, plan de pensiones, inmuebles, préstamos…</p>
                  <div className="row" style={{ justifyContent: "center" }}>
                    <button className="primary" onClick={() => nav("/accounts")}>Añadir cuentas</button>
                    <button onClick={() => nav("/imports")}>Importar extractos</button>
                    <button onClick={() => nav("/integrations")}>Conectar banco o exchange</button>
                  </div>
                </Empty>
              </Card>
            );
          return (
            <div className="stack" style={{ gap: 14 }}>
              {s.stale_assets.length > 0 && <Notice>Precios desactualizados: {s.stale_assets.join(", ")}. Añade una valoración o revisa el símbolo.</Notice>}
              <div className="grid cols-4">
                <Stat big label={t("Patrimonio neto")} value={<Money v={s.net_worth} />} delta={<><Money v={s.day_change} colored /> <Pct v={s.day_change_pct} signed colored /> {t("Hoy").toLowerCase()}</>} />
                <Stat label={t("Activos")} value={<Money v={s.assets_total} />} delta={<span className="muted">{t("Deudas")}: <Money v={s.liabilities_total} /></span>} />
                <Stat label={t("Liquidez")} value={<Money v={s.cash_total} />} delta={<span className="muted">{s.assets_total ? <Pct v={(s.cash_total / s.assets_total) * 100} decimals={1} /> : null} de los activos</span>} />
                <Stat label={t("Plusvalía latente")} value={<Money v={s.unrealized} colored />} delta={<span className="muted">Realizada: <Money v={s.realized_total} /> · Rentas: <Money v={s.income_total} /></span>} />
              </div>

              <div className="grid cols-3">
                <Card className="span-2" title={t("Evolución del patrimonio")} tools={<Seg options={RANGES} value={range} onChange={setRange} />}>
                  {perf.error ? <ErrorBox error={perf.error} /> : series.length > 1 ? <AreaChart points={series} /> : <Empty>Se necesitan al menos dos días de historial.</Empty>}
                </Card>
                <Card title={t("Por clase de activo")}>
                  <SegmentedBar items={s.breakdowns.asset_class ?? {}} labeler={(k) => label(ASSET_CLASSES, k)} />
                </Card>
              </div>

              <div className="grid cols-3">
                <Card title={t("Por entidad")}><RankedBars items={s.breakdowns.institution ?? {}} max={8} /></Card>
                <Card title={t("Fondo de emergencia")}>
                  <div className="stack">
                    {d.emergency_fund.months_covered === null ? <span className="muted">Registra gastos para estimarlo.</span> : (
                      <Status level={d.emergency_fund.status === "ok" ? "good" : d.emergency_fund.status === "low" ? "warning" : "critical"}>
                        {d.emergency_fund.months_covered.toFixed(1)} meses cubiertos (objetivo {d.emergency_fund.target_months})
                      </Status>
                    )}
                    <Progress value={d.emergency_fund.months_covered ?? 0} max={d.emergency_fund.target_months} label="Fondo de emergencia" />
                    <div className="small muted">Objetivo: <Money v={d.emergency_fund.target_amount} />{d.emergency_fund.gap > 0 && <> · faltan <Money v={d.emergency_fund.gap} /></>}</div>
                    <hr style={{ border: 0, borderTop: "1px solid var(--border)", width: "100%" }} />
                    <div className="small">{t("Tasa de ahorro")} (últimos 6 meses): <b><Pct v={d.cashflow_recent.savings_rate_pct} decimals={1} /></b></div>
                    <div className="small">{t("Gasto mensual medio")}: <b><Money v={d.cashflow_recent.avg_monthly_expense} /></b></div>
                  </div>
                </Card>
                <Card title={t("Próximos eventos")} tools={<Link to="/calendar" className="small">Ver calendario</Link>}>
                  {d.upcoming.length ? (
                    <ul className="list-plain">
                      {d.upcoming.slice(0, 7).map((e, i) => (
                        <li key={i}>
                          <span className="small muted nowrap">{date(e.date, locale)}</span>
                          <span style={{ flex: 1 }}>{e.title} <span className="small muted">· {label(EVENT_TYPES, e.type)}{e.estimated ? " (estimado)" : ""}</span></span>
                          {e.amount !== undefined && <Money v={e.amount} ccy={e.currency} />}
                        </li>
                      ))}
                    </ul>
                  ) : <Empty />}
                </Card>
              </div>

              <div className="grid cols-2">
                <Card title={t("Objetivos")} tools={<Link to="/planning" className="small">Gestionar</Link>}>
                  {d.goals.length ? d.goals.map((g) => (
                    <div key={g.id} style={{ marginBottom: 12 }}>
                      <div className="row" style={{ justifyContent: "space-between" }}>
                        <b>{g.name}</b>
                        <span className="small"><Money v={g.current} compact /> / <Money v={g.target} compact /> · <Pct v={g.progress_pct} decimals={0} /></span>
                      </div>
                      <Progress value={g.progress_pct} label={g.name} />
                      <div className="small muted">
                        {g.target_date && <>Para {date(g.target_date, locale)} · </>}
                        {g.monthly_needed !== null && <>necesitas <Money v={g.monthly_needed} />/mes · </>}
                        <Status level={g.on_track ? "good" : "warning"}>{g.on_track ? "en camino" : "por debajo del ritmo"}</Status>
                      </div>
                    </div>
                  )) : <Empty>Sin objetivos. Crea uno en Planificación.</Empty>}
                </Card>
                <Card title={t("Mayores movimientos de hoy")}>
                  {d.movers.filter((m) => m.day_change_base).length ? (
                    <ul className="list-plain">
                      {d.movers.filter((m) => m.day_change_base).slice(0, 8).map((m) => (
                        <li key={m.asset_id}><Link to={`/assets/${m.asset_id}`} style={{ flex: 1 }}>{m.name}</Link><Money v={m.day_change_base} colored /></li>
                      ))}
                    </ul>
                  ) : <Empty>Sin variaciones hoy (mercado cerrado o precios manuales).</Empty>}
                </Card>
              </div>

              <Card title={t("Posiciones")} hint={`${d.holdings.filter((h) => !h.closed).length} activos`}>
                <Table rows={d.holdings.filter((h) => !h.closed && !h.is_liability)} cols={holdingCols(t)} rowKey={(r) => `${r.asset_id}`} initialSort={{ key: "value_base", desc: true }} />
              </Card>
              {d.holdings.some((h) => h.is_liability && !h.closed) && (
                <Card title={t("Deudas")}>
                  <Table rows={d.holdings.filter((h) => h.is_liability && !h.closed)} rowKey={(r) => r.asset_id} cols={[
                    { key: "name", label: t("Nombre"), render: (r) => <Link to={`/assets/${r.asset_id}`}>{r.name}</Link> },
                    { key: "account_name", label: t("Cuenta") },
                    { key: "maturity_date", label: "Vencimiento", render: (r) => date(r.maturity_date, locale) },
                    { key: "value_base", label: "Pendiente", num: true, render: (r) => <Money v={Math.abs(r.value_base)} /> },
                  ]} />
                </Card>
              )}
              <Card title={t("Efectivo")}>
                <Table rows={d.cash} rowKey={(r) => `${r.account_id}-${r.currency}`} cols={[
                  { key: "account_name", label: t("Cuenta"), render: (r) => <Link to={`/accounts/${r.account_id}`}>{r.account_name}</Link> },
                  { key: "institution", label: t("Entidad") },
                  { key: "currency", label: t("Divisa") },
                  { key: "tae", label: "TAE", num: true, render: (r) => (r.tae ? <Pct v={r.tae} /> : "—") },
                  { key: "balance", label: "Saldo", num: true, sort: (r) => r.balance, render: (r) => <Money v={r.balance} ccy={r.currency} /> },
                  { key: "value_base", label: t("Valor"), num: true, sort: (r) => r.value_base, render: (r) => <Money v={r.value_base} /> },
                ]} initialSort={{ key: "value_base", desc: true }} />
              </Card>
            </div>
          );
        }}
      </Async>
    </>
  );
}

import { useState } from "react";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { useViewQuery } from "../lib/prefs";
import { ASSET_CLASSES, label, LIQUIDITY } from "../lib/labels";
import { diverging, RankedBars, SegmentedBar, useTokens } from "../components/charts";
import { Async, Card, Disclaimer, Empty, Money, PageHeader, Pct, Seg, Table, Tabs } from "../components/ui";

interface Exposure { assets_total: number; liabilities_total: number; net_worth: number; breakdowns: Record<string, Record<string, number>> }
interface Lookthrough { companies: { name: string; symbol: string; value: number; via: string[]; weight_pct: number }[]; sectors: { key: string; label: string; value: number; weight_pct: number }[]; coverage: { companies_pct: number; sectors_pct: number }; equity_total: number; note: string }
interface Fees { by_year: { year: number; trading: number; custody: number; loan_interest: number; other: number; total: number }[]; ter: { name: string; ter: number; value: number; annual_cost: number }[]; ter_annual_total: number; weighted_ter_pct: number }
interface Corr { keys: string[]; matrix: number[][] }

const DIMS: [string, string][] = [["asset_class", "Clase"], ["institution", "Entidad"], ["account", "Cuenta"], ["currency", "Divisa"], ["country", "País"], ["sector", "Sector"], ["liquidity", "Liquidez"], ["risk", "Riesgo"]];

function dimLabel(dim: string) {
  return (k: string) => (dim === "asset_class" ? label(ASSET_CLASSES, k) : dim === "liquidity" ? label(LIQUIDITY, k) : k === "??" ? "Sin país" : k === "?" ? "Sin clasificar" : k);
}

function CorrMatrix({ c }: { c: Corr }) {
  const tk = useTokens();
  if (!c.matrix.length) return <Empty>Hacen falta al menos dos activos con historial de precios de mercado.</Empty>;
  return (
    <div className="table-wrap">
      <table className="heatmap">
        <thead><tr><th />{c.keys.map((k) => <th key={k} title={k}>{k.slice(0, 10)}</th>)}</tr></thead>
        <tbody>
          {c.matrix.map((row, i) => (
            <tr key={c.keys[i]}>
              <th style={{ textAlign: "left" }}>{c.keys[i]}</th>
              {row.map((v, j) => {
                const bg = diverging(tk, v, 1);
                return <td key={j} className="cell" style={{ background: bg, color: Math.abs(v) > 0.6 ? "#fff" : undefined }} title={`${c.keys[i]} / ${c.keys[j]}: ${v.toFixed(2)}`}>{v.toFixed(2)}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="small muted">Correlación de rentabilidades diarias (−1 a 1). Azul = se mueven juntos; rojo = en sentido contrario.</p>
    </div>
  );
}

export default function Analysis() {
  const t = useT();
  const q = useViewQuery();
  const [tab, setTab] = useState<"exposure" | "look" | "fees" | "corr">("exposure");
  const [dim, setDim] = useState("asset_class");
  const exp = useApi<Exposure>("/analysis/exposure", q);
  const look = useApi<Lookthrough>(tab === "look" ? "/analysis/lookthrough" : null, q);
  const fees = useApi<Fees>(tab === "fees" ? "/analysis/fees" : null, q);
  const corr = useApi<Corr>(tab === "corr" ? "/analysis/correlations" : null, q);

  return (
    <>
      <PageHeader title={t("Análisis")} sub="Dónde está tu dinero, cuánto te cuesta y cómo se relaciona." />
      <Tabs value={tab} onChange={setTab} tabs={[["exposure", "Exposición"], ["look", "Transparencia de fondos"], ["fees", "Costes"], ["corr", "Correlaciones"]]} />
      {tab === "exposure" && (
        <Async state={exp}>
          {(e) => (
            <div className="grid cols-2">
              <Card title="Distribución" className="span-2" tools={<Seg options={DIMS as [string, string][]} value={dim} onChange={setDim} />}>
                <RankedBars items={e.breakdowns[dim] ?? {}} max={12} labeler={dimLabel(dim)} />
              </Card>
              <Card title="Por clase de activo"><SegmentedBar items={e.breakdowns.asset_class ?? {}} labeler={dimLabel("asset_class")} /></Card>
              <Card title="Por divisa"><SegmentedBar items={e.breakdowns.currency ?? {}} /></Card>
              <Card title="Por liquidez"><SegmentedBar items={e.breakdowns.liquidity ?? {}} labeler={dimLabel("liquidity")} /></Card>
              <Card title="Por país del activo/entidad"><SegmentedBar items={e.breakdowns.country ?? {}} labeler={dimLabel("country")} /></Card>
            </div>
          )}
        </Async>
      )}
      {tab === "look" && (
        <Async state={look}>
          {(l) => (
            <div className="grid cols-2">
              <Card title="Empresas (directo + a través de fondos)" hint={`Cobertura ${l.coverage.companies_pct.toFixed(0)} % de la renta variable`}>
                <Table rows={l.companies} rowKey={(r) => r.symbol + r.name} cols={[
                  { key: "name", label: "Empresa", render: (r) => <>{r.name}<div className="small muted">{r.via.join(", ")}</div></> },
                  { key: "value", label: t("Valor"), num: true, sort: (r) => r.value, render: (r) => <Money v={r.value} /> },
                  { key: "weight_pct", label: t("Peso"), num: true, sort: (r) => r.weight_pct, render: (r) => <Pct v={r.weight_pct} decimals={1} /> },
                ]} initialSort={{ key: "value", desc: true }} />
              </Card>
              <Card title="Sectores" hint={`Cobertura ${l.coverage.sectors_pct.toFixed(0)} %`}>
                <RankedBars items={l.sectors.map((s) => ({ label: s.label || s.key, value: s.value }))} />
              </Card>
              <Disclaimer>{l.note}</Disclaimer>
            </div>
          )}
        </Async>
      )}
      {tab === "fees" && (
        <Async state={fees}>
          {(f) => (
            <div className="grid cols-2">
              <Card title="Comisiones pagadas por año">
                <Table rows={f.by_year} rowKey={(r) => r.year} cols={[
                  { key: "year", label: "Año" },
                  { key: "trading", label: "Operativa", num: true, render: (r) => <Money v={r.trading} /> },
                  { key: "custody", label: "Custodia", num: true, render: (r) => <Money v={r.custody} /> },
                  { key: "loan_interest", label: "Intereses de deuda", num: true, render: (r) => <Money v={r.loan_interest} /> },
                  { key: "other", label: "Otras", num: true, render: (r) => <Money v={r.other} /> },
                  { key: "total", label: "Total", num: true, render: (r) => <b><Money v={r.total} /></b> },
                ]} />
              </Card>
              <Card title="Gastos corrientes de fondos y ETF (TER)" hint={<>Coste anual estimado <Money v={f.ter_annual_total} /> · TER medio ponderado <Pct v={f.weighted_ter_pct} decimals={3} /></>}>
                <Table rows={f.ter} rowKey={(r) => r.name} cols={[
                  { key: "name", label: t("Nombre") },
                  { key: "ter", label: "TER", num: true, render: (r) => <Pct v={r.ter} /> },
                  { key: "value", label: t("Valor"), num: true, render: (r) => <Money v={r.value} /> },
                  { key: "annual_cost", label: "Coste/año", num: true, sort: (r) => r.annual_cost, render: (r) => <Money v={r.annual_cost} /> },
                ]} initialSort={{ key: "annual_cost", desc: true }} />
              </Card>
            </div>
          )}
        </Async>
      )}
      {tab === "corr" && <Async state={corr}>{(c) => <Card title="Matriz de correlaciones (último año)"><CorrMatrix c={c} /></Card>}</Async>}
    </>
  );
}

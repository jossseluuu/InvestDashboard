import { useState } from "react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { usePrefs } from "../lib/prefs";
import { date } from "../lib/format";
import type { Performance as P } from "../lib/types";
import { AreaChart, IndexedLines, ReturnsHeatmap } from "../components/charts";
import { Async, Card, Disclaimer, Empty, ErrorBox, KV, Money, Notice, PageHeader, Pct, Select, Stat } from "../components/ui";

const PERIOD_LABEL: Record<string, string> = { "1D": "1 día", "1W": "1 semana", "1M": "1 mes", "3M": "3 meses", "6M": "6 meses", YTD: "Año en curso", "1Y": "1 año", "3Y": "3 años", "5Y": "5 años", MAX: "Desde el inicio" };

type Bench = { symbol: string; name: string; available: boolean; index?: { date: string; value: number }[]; return_pct?: number; same_flows_value?: number; actual_value?: number; difference?: number };

export default function Performance() {
  const t = useT();
  const { locale } = usePrefs();
  const [bench, setBench] = useState("");
  const benches = useApi<{ symbol: string; name: string }[]>("/performance/benchmarks");
  const perf = useApi<P>("/performance", { benchmark: bench || undefined });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const rebuild = async () => {
    setBusy(true);
    setErr(null);
    try {
      await api.post("/snapshots/rebuild");
      perf.reload();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader
        title={t("Rentabilidad")}
        sub="Rentabilidad ponderada por tiempo (TWR, aísla tus aportaciones) y por dinero (TIR/XIRR, la tuya real)."
        actions={<>
          <label className="row small">Comparar con
            <Select value={bench} onChange={setBench} options={(benches.data ?? []).map((b) => [b.symbol, b.name] as [string, string])} empty="— Sin índice —" style={{ width: 240 }} />
          </label>
          <button onClick={rebuild} disabled={busy}>{busy ? "Recalculando…" : "↻ Recalcular historial"}</button>
        </>}
      />
      <ErrorBox error={err} />
      <Async state={perf}>
        {(p) => {
          if (p.empty) return <Empty>Aún no hay historial. Añade movimientos y pulsa «Recalcular historial».</Empty>;
          const b = p.benchmark as Bench | undefined;
          const risk = p.risk;
          return (
            <div className="stack" style={{ gap: 14 }}>
              <div className="grid cols-4">
                <Stat label="TWR desde el inicio" value={<Pct v={p.periods?.MAX?.return_pct} signed colored />} delta={<span className="muted">anualizada <Pct v={p.periods?.MAX?.annualized_pct} signed /></span>} />
                <Stat label="TIR (XIRR) anual" value={<Pct v={p.xirr_pct} signed colored />} delta={<span className="muted">tu rentabilidad con tus aportaciones</span>} />
                <Stat label="Rentabilidad real (12 m)" value={<Pct v={p.real_return_pct} signed colored />} delta={<span className="muted">inflación IPC <Pct v={p.inflation_yoy_pct} /></span>} />
                <Stat label="Aportaciones netas" value={<Money v={p.net_contributions} />} delta={<span className="muted">{date(p.start, locale)} – {date(p.end, locale)}</span>} />
              </div>
              <Card title="Rentabilidad por periodo (TWR)">
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>Periodo</th><th className="num">Rentabilidad</th><th className="num">Anualizada</th></tr></thead>
                    <tbody>
                      {Object.entries(p.periods ?? {}).map(([k, v]) => (
                        <tr key={k}><td>{PERIOD_LABEL[k] ?? k}</td><td className="num"><Pct v={v.return_pct} signed colored /></td><td className="num">{v.annualized_pct !== null ? <Pct v={v.annualized_pct} signed /> : "—"}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
              <Card title={b?.available ? `Tu cartera vs ${b.name}` : "Rentabilidad acumulada (índice base 100)"}>
                {b && !b.available && <Notice>No hay datos de precio para {b.name} (¿sin conexión?).</Notice>}
                {p.twr_index && p.twr_index.length > 1 ? (
                  <IndexedLines series={[{ name: "Tu cartera (TWR)", points: p.twr_index }, ...(b?.available && b.index ? [{ name: b.name, points: b.index, dashed: true }] : [])]} />
                ) : <Empty />}
                {b?.available && (
                  <div className="grid cols-3" style={{ marginTop: 10 }}>
                    <KV items={[["Rentabilidad del índice", <Pct key="r" v={b.return_pct} signed colored />]]} />
                    <KV items={[["Si hubieras invertido igual en el índice", <Money key="s" v={b.same_flows_value} />]]} />
                    <KV items={[["Diferencia (tu valor − índice)", <Money key="d" v={b.difference} colored />]]} />
                  </div>
                )}
              </Card>
              <div className="grid cols-2">
                <Card title="Patrimonio neto">
                  {p.net_worth && <AreaChart points={p.net_worth.map((x) => ({ date: x.date, value: x.net_worth }))} />}
                </Card>
                <Card title="Riesgo">
                  {risk ? (
                    <KV items={[
                      ["Volatilidad anual", <Pct key="v" v={risk.volatility_pct} />],
                      ["Ratio de Sharpe", risk.sharpe?.toFixed(2) ?? "—"],
                      ["Ratio de Sortino", risk.sortino?.toFixed(2) ?? "— (pocos datos negativos)"],
                      ["Caída máxima", <span key="m"><Pct v={risk.max_drawdown_pct} colored /> <span className="small muted">{risk.peak_date && `${date(risk.peak_date, locale)} → ${date(risk.trough_date, locale)}`}</span></span>],
                      ["Caída actual desde máximos", <Pct key="c" v={risk.current_drawdown_pct} colored />],
                      ["Tipo sin riesgo usado", <Pct key="rf" v={risk.risk_free_pct} />],
                    ]} />
                  ) : <Empty />}
                  <Disclaimer>Métricas sobre la serie diaria del patrimonio invertido. Con poco historial o valoraciones manuales espaciadas son poco representativas.</Disclaimer>
                </Card>
              </div>
              <Card title="Rentabilidad mensual">
                <ReturnsHeatmap monthly={p.monthly ?? {}} yearly={p.calendar} />
              </Card>
            </div>
          );
        }}
      </Async>
    </>
  );
}

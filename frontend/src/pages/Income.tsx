import { useState } from "react";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { usePrefs, useViewQuery } from "../lib/prefs";
import { date } from "../lib/format";
import { label, TX_TYPES } from "../lib/labels";
import { BarSeries, RankedBars } from "../components/charts";
import { Async, Card, Disclaimer, Empty, Money, PageHeader, Select, Stat, Table } from "../components/ui";

interface IncomeResp {
  history: { months: ({ month: string; net: number } & Record<string, number | string>)[]; by_source: { name: string; amount: number }[]; totals: Record<string, number> };
  forecast: { by_month: { month: string; amount: number }[]; rows: { date: string; name: string; type: string; amount: number; basis: string }[]; monthly_avg: number; net_estimate: number; total: number; note: string };
}
// fixed order → fixed categorical slot, whichever types are present
const TYPES = ["interest", "dividend", "coupon", "rent", "staking_reward", "airdrop", "maturity_gain", "other"];

export default function Income() {
  const t = useT();
  const q = useViewQuery();
  const { locale } = usePrefs();
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState<string>("");
  const inc = useApi<IncomeResp>("/income", { ...q, year: year || undefined });
  const years: [string, string][] = Array.from({ length: 8 }, (_, i) => String(thisYear - i)).map((y) => [y, y]);

  return (
    <>
      <PageHeader title={t("Ingresos pasivos")} sub="Intereses, dividendos, cupones, alquileres y recompensas: cobrado y previsto." actions={
        <Select value={year} onChange={setYear} options={years} empty="Últimos 12 meses" style={{ width: 180 }} />
      } />
      <Async state={inc}>
        {(d) => {
          const h = d.history;
          const present = TYPES.filter((k) => h.months.some((m) => Number(m[k] ?? 0) !== 0));
          return (
            <div className="stack" style={{ gap: 14 }}>
              <div className="grid cols-4">
                <Stat label="Cobrado (bruto)" value={<Money v={h.totals.gross} />} />
                <Stat label="Cobrado (neto de retenciones)" value={<Money v={h.totals.net} />} />
                <Stat label="Previsto próximos 12 meses" value={<Money v={d.forecast.total} />} delta={<span className="muted">neto aprox. <Money v={d.forecast.net_estimate} /></span>} />
                <Stat label="Media mensual prevista" value={<Money v={d.forecast.monthly_avg} />} />
              </div>
              <Card title="Cobrado por mes y tipo">
                {h.months.length && present.length ? (
                  <BarSeries stacked labels={h.months.map((m) => m.month)} series={present.map((k) => ({ name: label(TX_TYPES, k), values: h.months.map((m) => Number(m[k] ?? 0)) }))} />
                ) : <Empty>Sin rentas cobradas en el periodo.</Empty>}
              </Card>
              <div className="grid cols-2">
                <Card title="Por origen"><RankedBars items={h.by_source.map((s) => ({ label: s.name, value: s.amount }))} /></Card>
                <Card title="Previsión mensual">
                  {d.forecast.by_month.length ? <BarSeries labels={d.forecast.by_month.map((m) => m.month)} series={[{ name: "Previsto", values: d.forecast.by_month.map((m) => m.amount) }]} height={200} /> : <Empty />}
                </Card>
              </div>
              <Card title="Detalle de la previsión">
                <Table rows={d.forecast.rows} rowKey={(r, i) => `${r.date}-${i}`} cols={[
                  { key: "date", label: t("Fecha"), sort: (r) => r.date, render: (r) => date(r.date, locale) },
                  { key: "name", label: "Origen" },
                  { key: "type", label: t("Tipo"), render: (r) => label(TX_TYPES, r.type) },
                  { key: "basis", label: "Base del cálculo" },
                  { key: "amount", label: t("Importe"), num: true, render: (r) => <Money v={r.amount} /> },
                ]} />
                <Disclaimer>{d.forecast.note}</Disclaimer>
              </Card>
            </div>
          );
        }}
      </Async>
    </>
  );
}

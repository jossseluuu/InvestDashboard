import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { usePrefs, useViewQuery } from "../lib/prefs";
import { date } from "../lib/format";
import { EVENT_TYPES, label } from "../lib/labels";
import type { CalendarEvent } from "../lib/types";
import { Async, Badge, Card, Empty, Field, Money, PageHeader, Select } from "../components/ui";

export default function Calendar() {
  const t = useT();
  const q = useViewQuery();
  const { locale } = usePrefs();
  const [from, setFrom] = useState(() => new Date(Date.now() - 7 * 864e5).toISOString().slice(0, 10));
  const [to, setTo] = useState(() => new Date(Date.now() + 365 * 864e5).toISOString().slice(0, 10));
  const [type, setType] = useState("");
  const cal = useApi<(CalendarEvent & { asset_id?: number })[]>("/calendar", { ...q, from, to });

  const groups = useMemo(() => {
    const g = new Map<string, (CalendarEvent & { asset_id?: number })[]>();
    for (const e of cal.data ?? []) {
      if (type && e.type !== type) continue;
      const k = e.date.slice(0, 7);
      g.set(k, [...(g.get(k) ?? []), e]);
    }
    return [...g.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [cal.data, type]);

  return (
    <>
      <PageHeader title={t("Calendario")} sub="Vencimientos, cupones, cuotas, aportaciones, dividendos estimados y plazos fiscales." />
      <Card>
        <div className="form-grid">
          <Field label="Desde"><input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
          <Field label="Hasta"><input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></Field>
          <Field label={t("Tipo")}><Select value={type} onChange={setType} options={EVENT_TYPES} empty="Todos" /></Field>
        </div>
      </Card>
      <div style={{ height: 14 }} />
      <Async state={cal}>
        {() => groups.length ? (
          <div className="stack" style={{ gap: 14 }}>
            {groups.map(([m, evs]) => {
              const sum = evs.reduce((s, e) => s + (e.amount ?? 0), 0);
              return (
                <Card key={m} title={new Date(`${m}-01T12:00:00`).toLocaleDateString(locale, { month: "long", year: "numeric" })} tools={sum ? <span className="small muted">Total con importe: <Money v={sum} /></span> : undefined}>
                  <ul className="list-plain">
                    {evs.map((e, i) => (
                      <li key={i}>
                        <span className="nowrap small" style={{ width: 90 }}>{date(e.date, locale)}</span>
                        <Badge>{label(EVENT_TYPES, e.type)}</Badge>
                        <span style={{ flex: 1 }}>{e.asset_id ? <Link to={`/assets/${e.asset_id}`}>{e.title}</Link> : e.title}{e.estimated && <span className="small muted"> (estimado)</span>}</span>
                        {e.amount !== undefined && <Money v={e.amount} ccy={e.currency} />}
                      </li>
                    ))}
                  </ul>
                </Card>
              );
            })}
          </div>
        ) : <Card><Empty>Sin eventos en el rango.</Empty></Card>}
      </Async>
    </>
  );
}

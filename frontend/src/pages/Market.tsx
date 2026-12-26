import { useState } from "react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { usePrefs } from "../lib/prefs";
import { date } from "../lib/format";
import { Async, Card, Empty, ErrorBox, Field, KV, Money, Notice, PageHeader, Pct, Select, Status, Table, Tabs } from "../components/ui";
import { AreaChart } from "../components/charts";

interface News { headline: string; summary?: string; url: string; source?: string; datetime?: number; ticker?: string }
interface Macro { inflation_yoy_pct: number | null; series: ({ series: string; date: string; value: number; label: string; source: string } | null)[]; last_sync: string | null }
interface Offer { id: number; provider: string; product_type: string; name: string | null; tae: number; term_months: number | null; max_amount: number | null; conditions: string | null; source_url: string | null; as_of: string }
interface Compare { rows: { name: string; type: string; balance: number; tae: number | null; annual_interest?: number; real_rate_pct?: number | null; maturity_date?: string | null; best_offer?: { provider: string; tae: number; annual_interest: number; gain: number; as_of: string } }[]; references: Record<string, { label: string; value: number; date: string } | null>; inflation_yoy_pct: number | null; idle_cash: number; offers: Offer[]; note: string }

const PRODUCT: Record<string, string> = { savings: "Cuenta remunerada", deposit: "Depósito", bill: "Letras del Tesoro", mmf: "Fondo monetario" };

export default function Market() {
  const t = useT();
  const [tab, setTab] = useState<"compare" | "quote" | "news" | "macro">("compare");
  return (
    <>
      <PageHeader title={t("Mercado")} sub="Comparador de remuneración del efectivo, cotizaciones, noticias de tus valores y datos macro." />
      <Tabs value={tab} onChange={setTab} tabs={[["compare", "¿Está bien pagado mi dinero?"], ["quote", "Cotizaciones"], ["news", "Noticias"], ["macro", "Macro"]]} />
      {tab === "compare" && <CompareTab />}
      {tab === "quote" && <QuoteTab />}
      {tab === "news" && <NewsTab />}
      {tab === "macro" && <MacroTab />}
    </>
  );
}

function CompareTab() {
  const { locale } = usePrefs();
  const c = useApi<Compare>("/market/compare");
  const [f, setF] = useState({ provider: "", product_type: "savings", name: "", tae: "", term_months: "", max_amount: "", conditions: "", source_url: "", as_of: new Date().toISOString().slice(0, 10) });
  const [err, setErr] = useState<string | null>(null);
  const add = async () => {
    setErr(null);
    try { await api.post("/market/offers", f); c.reload(); setF({ ...f, provider: "", name: "", tae: "", conditions: "", source_url: "" }); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <Async state={c}>
      {(d) => (
        <div className="stack" style={{ gap: 14 }}>
          {d.idle_cash > 0 && <Notice>Tienes <Money v={d.idle_cash} /> en cuentas corrientes sin remunerar. Con la inflación al <Pct v={d.inflation_yoy_pct} /> pierden poder adquisitivo.</Notice>}
          <div className="grid cols-3">
            {Object.entries(d.references).map(([k, r]) => r && <Card key={k} title={r.label}><div className="stat"><div className="value"><Pct v={r.value} /></div><div className="small muted">{date(r.date, locale)}</div></div></Card>)}
            <Card title="Inflación interanual (IPCA España)"><div className="stat"><div className="value"><Pct v={d.inflation_yoy_pct} /></div></div></Card>
          </div>
          <Card title="Tu efectivo y renta fija a corto">
            <Table rows={d.rows} rowKey={(r, i) => `${r.name}-${i}`} cols={[
              { key: "name", label: "Producto" },
              { key: "balance", label: "Saldo", num: true, render: (r) => <Money v={r.balance} /> },
              { key: "tae", label: "TAE", num: true, render: (r) => (r.tae ? <Pct v={r.tae} /> : <span className="muted">0 %</span>) },
              { key: "annual_interest", label: "Interés/año", num: true, render: (r) => (r.annual_interest !== undefined ? <Money v={r.annual_interest} /> : "—") },
              { key: "real", label: "Rent. real", num: true, render: (r) => (r.real_rate_pct !== undefined && r.real_rate_pct !== null ? <Pct v={r.real_rate_pct} signed colored /> : "—") },
              { key: "best", label: "Mejor oferta registrada", render: (r) => (r.best_offer ? <span>{r.best_offer.provider} <Pct v={r.best_offer.tae} /> → <Status level="good">+<Money v={r.best_offer.gain} />/año</Status><div className="small muted">dato del {date(r.best_offer.as_of, locale)}</div></span> : "—") },
            ]} />
          </Card>
          <Card title="Ofertas de referencia (las introduces tú, con su fuente)">
            <ErrorBox error={err} />
            <div className="form-grid">
              <Field label="Entidad"><input value={f.provider} onChange={(e) => setF({ ...f, provider: e.target.value })} /></Field>
              <Field label="Producto"><Select value={f.product_type} onChange={(v) => setF({ ...f, product_type: v })} options={PRODUCT} /></Field>
              <Field label="Nombre"><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
              <Field label="TAE %"><input type="number" step="0.01" value={f.tae} onChange={(e) => setF({ ...f, tae: e.target.value })} /></Field>
              <Field label="Plazo (meses)"><input type="number" value={f.term_months} onChange={(e) => setF({ ...f, term_months: e.target.value })} /></Field>
              <Field label="Importe máximo"><input type="number" value={f.max_amount} onChange={(e) => setF({ ...f, max_amount: e.target.value })} /></Field>
              <Field label="Condiciones"><input value={f.conditions} onChange={(e) => setF({ ...f, conditions: e.target.value })} /></Field>
              <Field label="URL de la fuente"><input type="url" value={f.source_url} onChange={(e) => setF({ ...f, source_url: e.target.value })} /></Field>
              <Field label="Fecha del dato"><input type="date" value={f.as_of} onChange={(e) => setF({ ...f, as_of: e.target.value })} /></Field>
              <div className="field"><span>&nbsp;</span><button className="primary" onClick={add} disabled={!f.provider || !f.tae}>Añadir</button></div>
            </div>
            <Table rows={d.offers} rowKey={(o) => o.id} cols={[
              { key: "provider", label: "Entidad", render: (o) => <>{o.provider} {o.name && <span className="muted">· {o.name}</span>}</> },
              { key: "product_type", label: "Producto", render: (o) => PRODUCT[o.product_type] ?? o.product_type },
              { key: "tae", label: "TAE", num: true, render: (o) => <Pct v={o.tae} /> },
              { key: "term_months", label: "Plazo", render: (o) => (o.term_months ? `${o.term_months} m` : "—") },
              { key: "conditions", label: "Condiciones", render: (o) => <span className="small">{o.conditions}</span> },
              { key: "as_of", label: "Dato del", render: (o) => <>{date(o.as_of, locale)} {o.source_url && <a href={o.source_url} target="_blank" rel="noreferrer">fuente</a>}</> },
              { key: "x", label: "", render: (o) => <button className="small danger" onClick={async () => { await api.del(`/market/offers/${o.id}`); c.reload(); }}>✕</button> },
            ]} empty="Sin ofertas registradas." />
            <p className="small muted">{d.note}</p>
          </Card>
        </div>
      )}
    </Async>
  );
}

function QuoteTab() {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<{ symbol: string; name: string; exchange?: string; type?: string }[]>([]);
  const [sym, setSym] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const quote = useApi<{ quote: { price: number; currency: string; as_of?: string; stale?: boolean } | null; meta: Record<string, unknown> | null }>(sym ? "/market/quote" : null, { symbol: sym ?? undefined, meta: 1 });
  const hist = useApi<{ date: string; close?: number; price?: number; value?: number }[]>(sym ? "/market/history" : null, { symbol: sym ?? undefined });
  const search = async () => {
    setErr(null);
    try { setResults(await api.get("/market/search", { q, limit: 12 })); } catch (e) { setErr((e as Error).message); }
  };
  const points = (hist.data ?? []).map((h) => ({ date: h.date, value: Number(h.close ?? h.price ?? h.value ?? 0) })).filter((p) => p.value);
  return (
    <div className="stack" style={{ gap: 14 }}>
      <Card>
        <form className="row" onSubmit={(e) => { e.preventDefault(); void search(); }}>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Nombre, ticker o ISIN" style={{ maxWidth: 360 }} />
          <button className="primary">Buscar</button>
        </form>
        <ErrorBox error={err} />
        {results.length > 0 && <div className="row" style={{ marginTop: 8 }}>{results.map((r) => <button key={r.symbol} className="small" onClick={() => setSym(r.symbol)}><b>{r.symbol}</b> {r.name} <span className="muted">{r.exchange}</span></button>)}</div>}
      </Card>
      {sym && (
        <div className="grid cols-3">
          <Card title={sym}>
            <Async state={quote}>
              {(d) => d.quote ? (
                <>
                  <div className="stat"><div className="value"><Money v={d.quote.price} ccy={d.quote.currency} /></div>{d.quote.stale && <Status level="warning">dato antiguo</Status>}</div>
                  {d.meta && <KV items={Object.entries(d.meta).filter(([, v]) => v !== null && typeof v !== "object").slice(0, 10).map(([k, v]) => [k, String(v)])} />}
                </>
              ) : <Empty>Sin cotización.</Empty>}
            </Async>
          </Card>
          <Card title="Último año" className="span-2">
            <Async state={hist}>{() => (points.length > 1 ? <AreaChart label="Precio" points={points} /> : <Empty />)}</Async>
          </Card>
        </div>
      )}
    </div>
  );
}

function NewsTab() {
  const { locale } = usePrefs();
  const [scope, setScope] = useState("portfolio");
  const n = useApi<News[] | { tickers: string[]; items: News[] }>("/market/news", { scope, days: 7 });
  return (
    <Card title="Noticias" tools={<Select value={scope} onChange={setScope} options={{ portfolio: "De mis acciones", general: "Mercado general" }} />}>
      <Async state={n}>
        {(d) => {
          const items = Array.isArray(d) ? d : d.items;
          if (!items.length) return <Empty>{!Array.isArray(d) && !d.tickers.length ? "No tienes acciones con símbolo." : "Sin noticias (¿falta FINNHUB_API_KEY en el servidor?)."}</Empty>;
          return (
            <ul className="list-plain">
              {items.map((x, i) => (
                <li key={i} style={{ display: "block" }}>
                  <a href={x.url} target="_blank" rel="noreferrer"><b>{x.headline}</b></a>
                  <div className="small muted">{x.ticker && `${x.ticker} · `}{x.source} · {x.datetime ? date(new Date(x.datetime * 1000).toISOString(), locale) : ""}</div>
                  {x.summary && <div className="small">{x.summary.slice(0, 280)}</div>}
                </li>
              ))}
            </ul>
          );
        }}
      </Async>
    </Card>
  );
}

function MacroTab() {
  const { locale } = usePrefs();
  const m = useApi<Macro>("/market/macro");
  const [err, setErr] = useState<string | null>(null);
  const sync = async () => {
    setErr(null);
    try { await api.post("/market/macro/sync"); m.reload(); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <Card title="Indicadores" tools={<button className="small" onClick={sync}>↻ Actualizar (BCE/Eurostat)</button>}>
      <ErrorBox error={err} />
      <Async state={m}>
        {(d) => (
          <>
            <KV items={[["Inflación interanual", <Pct key="i" v={d.inflation_yoy_pct} />], ...d.series.filter(Boolean).map((s) => [s!.label, <span key={s!.series}>{s!.value.toLocaleString(locale, { maximumFractionDigits: 3 })} <span className="small muted">({date(s!.date, locale)} · {s!.source})</span></span>] as [string, JSX.Element])]} />
            <p className="small muted">Última sincronización: {date(d.last_sync, locale)}</p>
          </>
        )}
      </Async>
    </Card>
  );
}

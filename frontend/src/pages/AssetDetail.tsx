import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { usePrefs, useViewQuery } from "../lib/prefs";
import { date } from "../lib/format";
import { ASSET_CLASSES, ASSET_KINDS, label, LIQUIDITY } from "../lib/labels";
import type { Asset, Holding, Transaction } from "../lib/types";
import { AreaChart } from "../components/charts";
import { DocUpload, TxForm, ValuationForm } from "../components/forms";
import { Async, Badge, Card, ErrorBox, Field, KV, Modal, Money, Notice, PageHeader, Pct, Select, Table } from "../components/ui";

interface Valuation { id: number; date: string; value: number; is_unit_price: boolean; source: string; notes: string | null }
interface SchedRow { n: number; date: string; payment: number; interest: number; principal: number; balance: number; rate?: number }
type Detail = Asset & {
  holding: Holding | null; transactions: Transaction[]; valuations: Valuation[];
  schedule?: SchedRow[]; loan_summary?: Record<string, unknown>;
  coupons?: { date: string; amount: number }[];
};

interface SimResult { gain: number; computable: number; cost: number; proceeds: number; estimated_tax_delta: number; note: string; lots: { acq_date: string; qty: number; cost: number }[]; warnings: string[]; disclaimer: string }

function SaleSimulator({ asset, onClose }: { asset: Detail; onClose: () => void }) {
  const [qty, setQty] = useState(String(asset.holding?.quantity ?? ""));
  const [price, setPrice] = useState(String(asset.holding?.price ?? ""));
  const [res, setRes] = useState<SimResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const { locale } = usePrefs();
  const run = async () => {
    setErr(null);
    try {
      setRes(await api.get<SimResult>("/tax/simulate-sale", { asset_id: asset.id, quantity: qty, price, currency: asset.currency }));
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <Modal title={`Simular venta — ${asset.name}`} onClose={onClose}>
      <div className="form-grid">
        <Field label="Cantidad"><input type="number" step="any" value={qty} onChange={(e) => setQty(e.target.value)} /></Field>
        <Field label={`Precio (${asset.currency})`}><input type="number" step="any" value={price} onChange={(e) => setPrice(e.target.value)} /></Field>
        <div className="field"><span>&nbsp;</span><button className="primary" onClick={run}>Calcular</button></div>
      </div>
      <ErrorBox error={err} />
      {res && (
        <div className="stack" style={{ marginTop: 12 }}>
          <KV items={[
            ["Valor de transmisión", <Money key="p" v={res.proceeds} ccy="EUR" />],
            ["Valor de adquisición (FIFO)", <Money key="c" v={res.cost} ccy="EUR" />],
            ["Ganancia / pérdida", <Money key="g" v={res.gain} ccy="EUR" colored />],
            ["Computable este año", <Money key="cg" v={res.computable} ccy="EUR" colored />],
            ["Impuesto adicional estimado", <Money key="t" v={res.estimated_tax_delta} ccy="EUR" />],
          ]} />
          {res.note && <Notice>{res.note}</Notice>}
          <div className="small muted">Lotes consumidos: {res.lots.map((l) => `${date(l.acq_date, locale)} (${l.qty})`).join(", ")}</div>
          <p className="disclaimer">{res.disclaimer}</p>
        </div>
      )}
    </Modal>
  );
}

export default function AssetDetail() {
  const { id } = useParams();
  const t = useT();
  const nav = useNavigate();
  const q = useViewQuery();
  const { locale } = usePrefs();
  const a = useApi<Detail>(`/assets/${id}`, q);
  const [modal, setModal] = useState<"" | "val" | "tx" | "sim" | "doc" | "edit">("");
  const [editTx, setEditTx] = useState<Transaction | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const done = () => { setModal(""); setEditTx(null); a.reload(); };

  const act = async (fn: () => Promise<unknown>) => {
    setErr(null);
    try { await fn(); a.reload(); } catch (e) { setErr((e as Error).message); }
  };

  return (
    <Async state={a}>
      {(d) => {
        const h = d.holding;
        const isLoan = d.valuation_method === "loan";
        const vals = [...d.valuations].sort((x, y) => x.date.localeCompare(y.date));
        return (
          <>
            <PageHeader
              title={<>{d.name} {d.needs_review && <Badge>revisar</Badge>} {d.archived && <Badge>archivado</Badge>}</>}
              sub={<>{label(ASSET_KINDS, d.kind)} · {label(ASSET_CLASSES, d.asset_class)} · <Link to={`/accounts/${d.account_id}`}>{d.account_name}</Link>{d.symbol && ` · ${d.symbol}`}{d.isin && ` · ${d.isin}`}</>}
              actions={<>
                <button onClick={() => setModal("tx")}>+ Movimiento</button>
                {!isLoan && <button onClick={() => setModal("val")}>+ Valoración</button>}
                {["stock", "etf", "fund", "crypto", "commodity", "bond_fund", "money_market_fund"].includes(d.kind) && <button onClick={() => setModal("sim")}>Simular venta</button>}
                <button onClick={() => setModal("doc")}>⤒ Documento</button>
                <button onClick={() => setModal("edit")}>{t("Editar")}</button>
                <button className="danger" onClick={() => window.confirm("¿Eliminar este activo y sus movimientos?") && act(async () => { await api.del(`/assets/${d.id}`, { force: 1 }); nav(`/accounts/${d.account_id}`); })}>{t("Eliminar")}</button>
              </>}
            />
            <ErrorBox error={err} />
            {h && (
              <div className="grid cols-4" style={{ marginBottom: 14 }}>
                <Card title={t("Valor")}><div className="stat"><div className="value"><Money v={isLoan ? Math.abs(h.value_base) : h.value_base} /></div>{h.currency !== "EUR" && <div className="small muted"><Money v={h.value} ccy={h.currency} /></div>}</div></Card>
                <Card title={t("Cantidad") + " · " + t("Precio")}>
                  <div>{h.quantity ? h.quantity.toLocaleString(locale, { maximumFractionDigits: 8 }) : "—"}</div>
                  <div className="small muted">{h.price !== null ? <Money v={h.price} ccy={h.price_currency} /> : "—"} {h.as_of && `a ${date(h.as_of, locale)}`} {h.status === "stale" && <Badge>antiguo</Badge>}</div>
                </Card>
                <Card title={t("Plusvalía latente")}>{h.cost_known ? <><Money v={h.unrealized_base} colored /> <Pct v={h.unrealized_pct} signed colored /><div className="small muted">Coste <Money v={h.cost_base} /></div></> : <span className="muted">Sin coste de adquisición registrado</span>}</Card>
                <Card title="Rentabilidad total">
                  <Money v={h.total_return_base} colored />
                  <div className="small muted">Realizado <Money v={h.realized_base} /> · Rentas <Money v={h.income_base} /> · TIR <Pct v={h.xirr_pct} signed /></div>
                </Card>
              </div>
            )}
            <div className="grid cols-3" style={{ marginBottom: 14 }}>
              <Card title="Ficha" className="">
                <KV items={[
                  ["Divisa", d.currency], ["País", d.country ?? "—"], ["Sector", d.sector ?? "—"], ["Liquidez", label(LIQUIDITY, d.liquidity)],
                  ["Riesgo", d.risk_level ?? "—"], ["TER", d.ter !== null ? `${d.ter} %` : "—"], ["Cotizado", d.listed ? "Sí" : "No"],
                  ["Traspasable sin tributar", d.transfer_eligible ? "Sí" : "No"], ["Fuente de precio", d.price_source],
                  ...Object.entries(d.params || {}).filter(([, v]) => typeof v !== "object").map(([k, v]) => [k, String(v)] as [string, string]),
                ]} />
              </Card>
              <Card title={isLoan ? "Saldo pendiente" : "Historial de valoración"} className="span-2">
                {isLoan && d.schedule ? (
                  <AreaChart label="Capital pendiente" points={d.schedule.map((r) => ({ date: r.date, value: r.balance }))} />
                ) : vals.length > 1 ? (
                  <AreaChart label={vals[0].is_unit_price ? "Precio por unidad" : "Valor"} points={vals.map((v) => ({ date: v.date, value: v.value }))} />
                ) : <p className="muted">Añade valoraciones para ver la evolución. Los precios de mercado se guardan aparte y se actualizan solos si el activo tiene símbolo.</p>}
              </Card>
            </div>
            {isLoan && d.loan_summary && (
              <Card title="Resumen del préstamo">
                {(() => {
                  const ls = d.loan_summary as unknown as { interest_paid: number; principal_paid: number; interest_remaining: number; payments_remaining: number; end_date: string | null; next_payment: SchedRow | null };
                  return (
                    <KV items={[
                      ["Capital amortizado", <Money key="a" v={ls.principal_paid} />],
                      ["Intereses pagados", <Money key="b" v={ls.interest_paid} />],
                      ["Intereses pendientes", <Money key="c" v={ls.interest_remaining} />],
                      ["Cuotas pendientes", ls.payments_remaining],
                      ["Próxima cuota", ls.next_payment ? <span key="d">{date(ls.next_payment.date, locale)} · <Money v={ls.next_payment.payment} /></span> : "—"],
                      ["Fin del préstamo", date(ls.end_date, locale)],
                    ]} />
                  );
                })()}
              </Card>
            )}
            {d.coupons && d.coupons.length > 0 && (
              <Card title="Próximos cupones">
                <Table rows={d.coupons} rowKey={(r, i) => `${r.date}-${i}`} cols={[{ key: "date", label: t("Fecha"), render: (r) => date(r.date, locale) }, { key: "type", label: t("Tipo"), render: (r) => ((r as { type?: string }).type === "maturity" ? "Amortización" : "Cupón") }, { key: "amount", label: t("Importe"), num: true, render: (r) => <Money v={r.amount} ccy={d.currency} /> }]} />
              </Card>
            )}
            <div style={{ height: 14 }} />
            <Card title={t("Movimientos")}>
              <Table rows={d.transactions} rowKey={(r) => r.id} cols={[
                { key: "date", label: t("Fecha"), sort: (r) => r.date, render: (r) => date(r.date, locale) },
                { key: "type", label: t("Tipo") },
                { key: "quantity", label: t("Cantidad"), num: true, render: (r) => r.quantity ?? "—" },
                { key: "price", label: t("Precio"), num: true, render: (r) => (r.price !== null ? <Money v={r.price} ccy={r.currency} /> : "—") },
                { key: "amount", label: t("Importe"), num: true, render: (r) => <Money v={r.amount} ccy={r.currency} /> },
                { key: "fee", label: t("Comisión"), num: true, render: (r) => (r.fee ? <Money v={r.fee} ccy={r.currency} /> : "—") },
                { key: "tax", label: "Retención", num: true, render: (r) => (r.tax_withheld || r.tax_withheld_foreign ? <Money v={r.tax_withheld + r.tax_withheld_foreign} ccy={r.currency} /> : "—") },
                { key: "x", label: "", render: (r) => <span className="row"><button className="small" onClick={() => setEditTx(r)}>{t("Editar")}</button><button className="small danger" onClick={() => window.confirm("¿Eliminar movimiento?") && act(() => api.del(`/transactions/${r.id}`))}>✕</button></span> },
              ]} initialSort={{ key: "date", desc: true }} />
            </Card>
            {!isLoan && d.valuations.length > 0 && (
              <Card title="Valoraciones">
                <Table rows={d.valuations} rowKey={(r) => r.id} cols={[
                  { key: "date", label: t("Fecha"), sort: (r) => r.date, render: (r) => date(r.date, locale) },
                  { key: "value", label: t("Valor"), num: true, render: (r) => <Money v={r.value} ccy={d.currency} /> },
                  { key: "is_unit_price", label: "Tipo", render: (r) => (r.is_unit_price ? "Precio por unidad" : "Valor total") },
                  { key: "source", label: "Fuente" },
                  { key: "x", label: "", render: (r) => <button className="small danger" onClick={() => act(() => api.del(`/valuations/${r.id}`))}>✕</button> },
                ]} initialSort={{ key: "date", desc: true }} />
              </Card>
            )}
            {modal === "val" && <ValuationForm assetId={d.id} defaultUnit={vals[vals.length - 1]?.is_unit_price ?? d.valuation_method === "market"} onClose={() => setModal("")} onSaved={done} />}
            {(modal === "tx" || editTx) && <TxForm tx={editTx ?? undefined} accountId={d.account_id} assetId={d.id} onClose={() => { setModal(""); setEditTx(null); }} onSaved={done} />}
            {modal === "sim" && <SaleSimulator asset={d} onClose={() => setModal("")} />}
            {modal === "doc" && <DocUpload defaults={{ asset_id: d.id, account_id: d.account_id, category: "contract" }} onClose={() => setModal("")} onSaved={done} />}
            {modal === "edit" && <AssetEdit asset={d} onClose={() => setModal("")} onSaved={done} />}
          </>
        );
      }}
    </Async>
  );
}

function AssetEdit({ asset, onClose, onSaved }: { asset: Asset; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({
    name: asset.name, symbol: asset.symbol ?? "", isin: asset.isin ?? "", ter: asset.ter?.toString() ?? "", country: asset.country ?? "", sector: asset.sector ?? "",
    liquidity: asset.liquidity ?? "", risk_level: asset.risk_level?.toString() ?? "", price_source: asset.price_source, asset_class: asset.asset_class,
    needs_review: asset.needs_review, archived: asset.archived, notes: asset.notes ?? "", params: JSON.stringify(asset.params ?? {}, null, 1),
  });
  const [err, setErr] = useState<string | null>(null);
  const set = (k: keyof typeof f) => (e: { target: { value: string; checked?: boolean; type?: string } }) => setF((o) => ({ ...o, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));
  const save = async () => {
    setErr(null);
    try {
      const params = JSON.parse(f.params || "{}");
      await api.put(`/assets/${asset.id}`, { ...f, params, ter: f.ter || null, risk_level: f.risk_level || null, symbol: f.symbol || null, isin: f.isin || null });
      onSaved();
    } catch (e) {
      setErr(e instanceof SyntaxError ? "Parámetros: JSON no válido" : (e as Error).message);
    }
  };
  return (
    <Modal title="Editar activo" onClose={onClose} wide footer={<><button onClick={onClose}>Cancelar</button><button className="primary" onClick={save}>Guardar</button></>}>
      <ErrorBox error={err} />
      <div className="form-grid">
        <Field label="Nombre"><input value={f.name} onChange={set("name")} /></Field>
        <Field label="Símbolo"><input value={f.symbol} onChange={set("symbol")} /></Field>
        <Field label="ISIN"><input value={f.isin} onChange={set("isin")} maxLength={12} /></Field>
        <Field label="TER %"><input value={f.ter} onChange={set("ter")} type="number" step="0.01" /></Field>
        <Field label="País"><input value={f.country} onChange={set("country")} maxLength={2} /></Field>
        <Field label="Sector"><input value={f.sector} onChange={set("sector")} /></Field>
        <Field label="Clase de activo"><Select value={f.asset_class} onChange={(v) => setF((o) => ({ ...o, asset_class: v }))} options={ASSET_CLASSES} /></Field>
        <Field label="Liquidez"><Select value={f.liquidity} onChange={(v) => setF((o) => ({ ...o, liquidity: v }))} options={LIQUIDITY} /></Field>
        <Field label="Riesgo 1–7"><input value={f.risk_level} onChange={set("risk_level")} type="number" min={1} max={7} /></Field>
        <Field label="Fuente de precio"><Select value={f.price_source} onChange={(v) => setF((o) => ({ ...o, price_source: v }))} options={{ yfinance: "Yahoo Finance", ft: "Financial Times", coingecko: "CoinGecko", metal: "Metales", manual: "Manual", none: "Ninguna" }} /></Field>
      </div>
      <div className="row">
        <label className="inline-check"><input type="checkbox" checked={f.needs_review} onChange={set("needs_review")} /> Necesita revisión</label>
        <label className="inline-check"><input type="checkbox" checked={f.archived} onChange={set("archived")} /> Archivado</label>
      </div>
      <Field label="Parámetros (avanzado, JSON)" help="TAE, vencimiento, cupón, capital del préstamo, revisiones de tipo (rate_changes), amortizaciones anticipadas (prepayments)…"><textarea className="mono" rows={6} value={f.params} onChange={set("params")} /></Field>
      <Field label="Notas"><textarea value={f.notes} onChange={set("notes")} /></Field>
    </Modal>
  );
}

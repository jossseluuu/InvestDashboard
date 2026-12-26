// Create/edit forms: accounts, assets (wizard by valuation method), transactions, transfers, valuations, documents.
import { FormEvent, ReactNode, useState } from "react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { today } from "../lib/format";
import { ACCOUNT_TYPES, ASSET_KINDS, DOC_CATEGORIES, LIQUIDITY, TX_TYPES } from "../lib/labels";
import type { Account, Category, Enums, Transaction } from "../lib/types";
import { ErrorBox, Field, Modal, Notice, Select } from "./ui";

type Vals = Record<string, string | boolean>;

export function useForm(initial: Vals) {
  const [v, setV] = useState<Vals>(initial);
  const s = (k: string) => (e: { target: { value: string; type?: string; checked?: boolean } } | string | boolean) => {
    const val = typeof e === "object" ? (e.target.type === "checkbox" ? !!e.target.checked : e.target.value) : e;
    setV((o) => ({ ...o, [k]: val }));
  };
  const str = (k: string) => (typeof v[k] === "string" ? (v[k] as string) : "");
  return { v, setV, s, str };
}

/** Strip empty strings so the API applies its defaults. */
export function clean<T extends Record<string, unknown>>(o: T): Partial<T> {
  const out: Record<string, unknown> = {};
  for (const [k, val] of Object.entries(o)) if (val !== "" && val !== undefined && val !== null) out[k] = val;
  return out as Partial<T>;
}

function FormModal({ title, onClose, onSubmit, busy, error, children, submitLabel = "Guardar", wide }: {
  title: ReactNode; onClose: () => void; onSubmit: () => Promise<void>; busy: boolean; error: string | null; children: ReactNode; submitLabel?: string; wide?: boolean;
}) {
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void onSubmit();
  };
  return (
    <Modal title={title} onClose={onClose} wide={wide}>
      <form onSubmit={submit} className="stack">
        <ErrorBox error={error} />
        {children}
        <div className="row end">
          <button type="button" onClick={onClose}>Cancelar</button>
          <button className="primary" disabled={busy}>{busy ? "Guardando…" : submitLabel}</button>
        </div>
      </form>
    </Modal>
  );
}

function useSubmit(fn: () => Promise<void>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return { run, busy, error };
}

// ── account ─────────────────────────────────────────────────────────────────

export function AccountForm({ account, onClose, onSaved }: { account?: Account; onClose: () => void; onSaved: () => void }) {
  const f = useForm({
    name: account?.name ?? "", type: account?.type ?? "checking", institution: account?.institution ?? "",
    currency: account?.currency ?? "EUR", country: account?.country ?? "ES", iban: "", notes: account?.notes ?? "",
    tae: String((account?.params?.tae as number | undefined) ?? ""), opening_balance: "", opening_date: today(),
    track_cash: account?.track_cash ?? true, multi_currency: Boolean(account?.params?.multi_currency), archived: account?.archived ?? false,
  });
  const { v, s, str } = f;
  const sub = useSubmit(async () => {
    const params: Record<string, unknown> = { multi_currency: !!v.multi_currency };
    if (str("tae")) params.tae = Number(str("tae"));
    const body = clean({
      name: str("name"), type: str("type"), institution: str("institution"), currency: str("currency"), country: str("country"),
      iban: str("iban") || undefined, notes: str("notes"), track_cash: !!v.track_cash, params, archived: !!v.archived,
      ...(account ? {} : { opening_balance: str("opening_balance"), opening_date: str("opening_date") }),
    });
    if (account) await api.put(`/accounts/${account.id}`, body);
    else await api.post("/accounts", body);
    onSaved();
  });
  return (
    <FormModal title={account ? `Editar ${account.name}` : "Nueva cuenta"} onClose={onClose} onSubmit={sub.run} busy={sub.busy} error={sub.error}>
      <div className="form-grid">
        <Field label="Nombre"><input required value={str("name")} onChange={s("name")} /></Field>
        <Field label="Tipo"><Select value={str("type")} onChange={s("type")} options={ACCOUNT_TYPES} /></Field>
        <Field label="Entidad"><input value={str("institution")} onChange={s("institution")} placeholder="Banco, bróker, exchange…" /></Field>
        <Field label="Divisa"><input value={str("currency")} onChange={s("currency")} maxLength={3} /></Field>
        <Field label="País de la entidad" help="Determina si cuenta para el modelo 720/721 (≠ ES)."><input value={str("country")} onChange={s("country")} maxLength={2} /></Field>
        <Field label={account?.iban_masked ? `IBAN (actual ${account.iban_masked})` : "IBAN (opcional, se cifra)"}><input value={str("iban")} onChange={s("iban")} autoComplete="off" /></Field>
        {["savings", "checking"].includes(str("type")) && <Field label="TAE %" help="Para estimar intereses y compararla con ofertas."><input type="number" step="0.01" value={str("tae")} onChange={s("tae")} /></Field>}
        {!account && (
          <>
            <Field label="Saldo inicial" help="Opcional: saldo de efectivo en la fecha indicada."><input type="number" step="0.01" value={str("opening_balance")} onChange={s("opening_balance")} /></Field>
            <Field label="Fecha del saldo inicial"><input type="date" value={str("opening_date")} onChange={s("opening_date")} /></Field>
          </>
        )}
      </div>
      <div className="row">
        <label className="inline-check"><input type="checkbox" checked={!!v.track_cash} onChange={s("track_cash")} /> Llevar saldo de efectivo</label>
        <label className="inline-check" title="Si está activo, cada divisa tiene su propio saldo; si no, las operaciones en otra divisa se convierten a la divisa de la cuenta."><input type="checkbox" checked={!!v.multi_currency} onChange={s("multi_currency")} /> Cuenta multidivisa</label>
        {account && <label className="inline-check"><input type="checkbox" checked={!!v.archived} onChange={s("archived")} /> Archivada</label>}
      </div>
      <Field label="Notas"><textarea value={str("notes")} onChange={s("notes")} /></Field>
    </FormModal>
  );
}

// ── asset wizard ────────────────────────────────────────────────────────────

const KIND_GROUPS: [string, string[]][] = [
  ["Mercado (precio automático o manual)", ["stock", "etf", "fund", "money_market_fund", "bond_fund", "crypto", "commodity", "pension"]],
  ["Renta fija y depósitos", ["deposit", "bill", "bond"]],
  ["Bienes y otros activos (valoración manual)", ["real_estate", "vehicle", "collectible", "private_equity", "p2p", "loan_given", "insurance", "other"]],
  ["Deudas", ["mortgage", "loan", "credit_card_debt"]],
];

export function AssetWizard({ accountId, onClose, onSaved }: { accountId?: number; onClose: () => void; onSaved: (id: number) => void }) {
  const enums = useApi<Enums>("/meta/enums");
  const accounts = useApi<Account[]>("/accounts", { values: 0 });
  const [kind, setKind] = useState<string>("");
  const f = useForm({
    account_id: accountId ? String(accountId) : "", name: "", symbol: "", isin: "", currency: "EUR", ter: "", country: "", sector: "",
    risk_level: "", liquidity: "",
    // initial position
    with_initial: true, ini_date: today(), quantity: "", price: "", amount: "", fee: "", fx_rate: "", from_cash: true,
    // fixed income
    tae: "", start_date: today(), maturity_date: "", payout: "maturity", face_value: "1000", coupon_rate: "", frequency: "1", quote_pct: true,
    // loans
    principal: "", annual_rate: "", term_months: "", loan_start: today(),
    // manual valuation
    val_value: "", val_date: today(), val_unit: "total", cost: "", is_habitual: false, cadastral_value: "", depreciation_pct: "",
  });
  const { v, s, str } = f;
  const method = kind ? enums.data?.asset_kinds[kind]?.valuation : undefined;
  const [results, setResults] = useState<{ symbol: string; name: string; exchange?: string; type?: string }[]>([]);

  const search = async () => {
    if (!str("name") && !str("symbol")) return;
    try {
      setResults(await api.get("/market/search", { q: str("symbol") || str("name"), limit: 8 }));
    } catch {
      setResults([]);
    }
  };

  const sub = useSubmit(async () => {
    const params: Record<string, unknown> = {};
    let initial: Record<string, unknown> | undefined;
    let valuation: Record<string, unknown> | undefined;
    if (method === "market") {
      if (v.with_initial) initial = clean({ date: str("ini_date"), quantity: str("quantity"), price: str("price"), fee: str("fee"), fx_rate: str("fx_rate"), from_cash: !!v.from_cash });
    } else if (method === "fixed_income") {
      if (kind === "deposit") {
        Object.assign(params, { tae: Number(str("tae")), start_date: str("start_date"), maturity_date: str("maturity_date"), payout: str("payout") });
        initial = { date: str("start_date"), amount: str("amount"), from_cash: !!v.from_cash };
      } else {
        Object.assign(params, { face_value: Number(str("face_value")), maturity_date: str("maturity_date") });
        if (kind === "bond") Object.assign(params, { coupon_rate: Number(str("coupon_rate")), frequency: Number(str("frequency")), quote_pct: !!v.quote_pct });
        initial = clean({ date: str("ini_date"), quantity: str("quantity"), price: str("price"), fee: str("fee"), from_cash: !!v.from_cash });
      }
    } else if (method === "loan") {
      Object.assign(params, { principal: str("principal"), annual_rate: str("annual_rate"), term_months: Number(str("term_months")), start_date: str("loan_start") });
    } else {
      if (str("val_value")) valuation = { date: str("val_date"), value: str("val_value"), is_unit_price: str("val_unit") === "unit" };
      if (str("cost")) initial = clean({ date: str("ini_date"), amount: str("cost"), quantity: str("val_unit") === "unit" ? str("quantity") : "", from_cash: !!v.from_cash });
      if (kind === "real_estate") Object.assign(params, { is_habitual: !!v.is_habitual, ...(str("cadastral_value") ? { cadastral_value: Number(str("cadastral_value")) } : {}) });
      if (kind === "vehicle" && str("depreciation_pct")) params.depreciation_pct = Number(str("depreciation_pct"));
    }
    const body = clean({
      account_id: Number(str("account_id")), kind, name: str("name"), symbol: str("symbol"), isin: str("isin"), currency: str("currency"),
      ter: str("ter"), country: str("country"), sector: str("sector"), risk_level: str("risk_level"), liquidity: str("liquidity"),
      params, initial, valuation,
    });
    const a = await api.post<{ id: number }>("/assets", body);
    onSaved(a.id);
  });

  if (!kind) {
    return (
      <Modal title="Añadir activo o deuda — 1. ¿Qué es?" onClose={onClose} wide>
        <div className="stack">
          {KIND_GROUPS.map(([g, kinds]) => (
            <div key={g}>
              <h3 style={{ marginBottom: 6 }}>{g}</h3>
              <div className="row">
                {kinds.map((k) => <button key={k} onClick={() => setKind(k)}>{ASSET_KINDS[k] ?? k}</button>)}
              </div>
            </div>
          ))}
        </div>
      </Modal>
    );
  }

  const accOpts: [number, string][] = (accounts.data ?? []).filter((a) => !a.archived).map((a) => [a.id, `${a.name} (${ACCOUNT_TYPES[a.type] ?? a.type})`]);
  return (
    <FormModal title={`Añadir: ${ASSET_KINDS[kind] ?? kind}`} onClose={onClose} onSubmit={sub.run} busy={sub.busy} error={sub.error} wide submitLabel="Crear">
      <div className="row"><button type="button" className="small" onClick={() => setKind("")}>← Cambiar tipo</button></div>
      <div className="form-grid">
        <Field label="Cuenta"><Select required value={str("account_id")} onChange={s("account_id")} options={accOpts} empty="— Elige cuenta —" /></Field>
        <Field label="Nombre"><input required value={str("name")} onChange={s("name")} /></Field>
        <Field label="Divisa"><input value={str("currency")} onChange={s("currency")} maxLength={3} /></Field>
        {method === "market" && (
          <>
            <Field label="Símbolo (Yahoo Finance)" help="Opcional: si lo indicas, el precio se actualiza solo."><div className="row" style={{ flexWrap: "nowrap" }}><input value={str("symbol")} onChange={s("symbol")} /><button type="button" className="small" onClick={search}>Buscar</button></div></Field>
            <Field label="ISIN"><input value={str("isin")} onChange={s("isin")} maxLength={12} /></Field>
            <Field label="TER / gastos %"><input type="number" step="0.01" value={str("ter")} onChange={s("ter")} /></Field>
          </>
        )}
        <Field label="País del emisor"><input value={str("country")} onChange={s("country")} maxLength={2} /></Field>
        <Field label="Sector"><input value={str("sector")} onChange={s("sector")} /></Field>
        <Field label="Riesgo (1–7)"><input type="number" min={1} max={7} value={str("risk_level")} onChange={s("risk_level")} /></Field>
        <Field label="Liquidez"><Select value={str("liquidity")} onChange={s("liquidity")} options={LIQUIDITY} empty="Automática" /></Field>
      </div>
      {results.length > 0 && (
        <div className="card">
          <div className="small muted">Resultados — pulsa para usar:</div>
          {results.map((r) => (
            <button type="button" className="small ghost" key={r.symbol} onClick={() => { f.setV((o) => ({ ...o, symbol: r.symbol, name: o.name || r.name })); setResults([]); }}>
              <b>{r.symbol}</b> {r.name} <span className="muted">{r.exchange} {r.type}</span>
            </button>
          ))}
        </div>
      )}

      {method === "market" && (
        <fieldset className="card">
          <legend><label className="inline-check"><input type="checkbox" checked={!!v.with_initial} onChange={s("with_initial")} /> Registrar compra / posición inicial</label></legend>
          {v.with_initial && (
            <div className="form-grid">
              <Field label="Fecha"><input type="date" value={str("ini_date")} onChange={s("ini_date")} /></Field>
              <Field label={kind === "pension" ? "Participaciones" : "Cantidad (títulos/unidades)"}><input required type="number" step="any" value={str("quantity")} onChange={s("quantity")} /></Field>
              <Field label="Precio por unidad"><input required type="number" step="any" value={str("price")} onChange={s("price")} /></Field>
              <Field label="Comisión"><input type="number" step="any" value={str("fee")} onChange={s("fee")} /></Field>
              <Field label="Tipo de cambio" help="Unidades de divisa de la cuenta por 1 de la divisa del activo. Vacío = BCE."><input type="number" step="any" value={str("fx_rate")} onChange={s("fx_rate")} /></Field>
              <label className="inline-check"><input type="checkbox" checked={!!v.from_cash} onChange={s("from_cash")} /> Pagado con el efectivo de la cuenta (si no, es una posición traída de fuera)</label>
            </div>
          )}
        </fieldset>
      )}

      {method === "fixed_income" && kind === "deposit" && (
        <div className="form-grid">
          <Field label="Importe"><input required type="number" step="0.01" value={str("amount")} onChange={s("amount")} /></Field>
          <Field label="TAE %"><input required type="number" step="0.01" value={str("tae")} onChange={s("tae")} /></Field>
          <Field label="Fecha de inicio"><input type="date" value={str("start_date")} onChange={s("start_date")} /></Field>
          <Field label="Vencimiento"><input required type="date" value={str("maturity_date")} onChange={s("maturity_date")} /></Field>
          <Field label="Pago de intereses"><Select value={str("payout")} onChange={s("payout")} options={{ maturity: "Al vencimiento", monthly: "Mensual", quarterly: "Trimestral", yearly: "Anual" }} /></Field>
          <label className="inline-check"><input type="checkbox" checked={!!v.from_cash} onChange={s("from_cash")} /> Sale del efectivo de la cuenta</label>
        </div>
      )}
      {method === "fixed_income" && kind !== "deposit" && (
        <div className="form-grid">
          <Field label="Nominal por título"><input type="number" value={str("face_value")} onChange={s("face_value")} /></Field>
          <Field label="Vencimiento"><input required type="date" value={str("maturity_date")} onChange={s("maturity_date")} /></Field>
          {kind === "bond" && (
            <>
              <Field label="Cupón anual %"><input required type="number" step="0.001" value={str("coupon_rate")} onChange={s("coupon_rate")} /></Field>
              <Field label="Pagos por año"><Select value={str("frequency")} onChange={s("frequency")} options={{ 1: "Anual", 2: "Semestral", 4: "Trimestral", 12: "Mensual" }} /></Field>
            </>
          )}
          <Field label="Fecha de compra"><input type="date" value={str("ini_date")} onChange={s("ini_date")} /></Field>
          <Field label="Nº de títulos"><input required type="number" step="any" value={str("quantity")} onChange={s("quantity")} /></Field>
          <Field label="Precio por título (€)" help="Para una Letra de 1.000 € comprada al 97,24 % indica 972,40."><input required type="number" step="any" value={str("price")} onChange={s("price")} /></Field>
          <Field label="Comisión"><input type="number" step="any" value={str("fee")} onChange={s("fee")} /></Field>
          <label className="inline-check"><input type="checkbox" checked={!!v.from_cash} onChange={s("from_cash")} /> Sale del efectivo de la cuenta</label>
        </div>
      )}

      {method === "loan" && (
        <div className="form-grid">
          <Field label="Capital inicial"><input required type="number" step="0.01" value={str("principal")} onChange={s("principal")} /></Field>
          <Field label="Tipo de interés anual %"><input required type="number" step="0.001" value={str("annual_rate")} onChange={s("annual_rate")} /></Field>
          <Field label="Plazo (meses)"><input required type="number" value={str("term_months")} onChange={s("term_months")} /></Field>
          <Field label="Fecha de firma"><input type="date" value={str("loan_start")} onChange={s("loan_start")} /></Field>
          <Notice kind="info">Se calcula el cuadro de amortización (sistema francés). Revisiones de tipo y amortizaciones anticipadas se añaden después desde la ficha.</Notice>
        </div>
      )}

      {method === "manual" && (
        <>
          <div className="form-grid">
            <Field label="¿Qué valor indicas?">
              <Select value={str("val_unit")} onChange={s("val_unit")} options={{ total: "Valor TOTAL de la posición", unit: "Precio POR UNIDAD" }} />
            </Field>
            <Field label={str("val_unit") === "unit" ? "Precio por unidad actual" : "Valor total actual"}><input type="number" step="any" value={str("val_value")} onChange={s("val_value")} /></Field>
            <Field label="Fecha de la valoración"><input type="date" value={str("val_date")} onChange={s("val_date")} /></Field>
            {str("val_unit") === "unit" && <Field label="Unidades"><input type="number" step="any" value={str("quantity")} onChange={s("quantity")} /></Field>}
            <Field label="Coste de adquisición total" help="Opcional. Sin coste no se calcula plusvalía."><input type="number" step="any" value={str("cost")} onChange={s("cost")} /></Field>
            <Field label="Fecha de adquisición"><input type="date" value={str("ini_date")} onChange={s("ini_date")} /></Field>
            {kind === "real_estate" && <Field label="Valor catastral" help="Para Patrimonio e imputación de rentas."><input type="number" value={str("cadastral_value")} onChange={s("cadastral_value")} /></Field>}
            {kind === "vehicle" && <Field label="Depreciación anual %"><input type="number" value={str("depreciation_pct")} onChange={s("depreciation_pct")} /></Field>}
          </div>
          <div className="row">
            {kind === "real_estate" && <label className="inline-check"><input type="checkbox" checked={!!v.is_habitual} onChange={s("is_habitual")} /> Vivienda habitual</label>}
            {str("cost") && <label className="inline-check"><input type="checkbox" checked={!!v.from_cash} onChange={s("from_cash")} /> Pagado con el efectivo de la cuenta</label>}
          </div>
        </>
      )}
    </FormModal>
  );
}

// ── valuation ───────────────────────────────────────────────────────────────

export function ValuationForm({ assetId, onClose, onSaved, defaultUnit }: { assetId: number; onClose: () => void; onSaved: () => void; defaultUnit?: boolean }) {
  const f = useForm({ date: today(), value: "", unit: defaultUnit ? "unit" : "total", notes: "" });
  const sub = useSubmit(async () => {
    await api.post(`/assets/${assetId}/valuations`, { date: f.str("date"), value: f.str("value"), is_unit_price: f.str("unit") === "unit", notes: f.str("notes") || undefined });
    onSaved();
  });
  return (
    <FormModal title="Nueva valoración" onClose={onClose} onSubmit={sub.run} busy={sub.busy} error={sub.error}>
      <div className="form-grid">
        <Field label="Fecha"><input type="date" value={f.str("date")} onChange={f.s("date")} /></Field>
        <Field label="El valor es"><Select value={f.str("unit")} onChange={f.s("unit")} options={{ total: "Total de la posición", unit: "Precio por unidad" }} /></Field>
        <Field label="Valor"><input required type="number" step="any" value={f.str("value")} onChange={f.s("value")} /></Field>
      </div>
      <Field label="Notas"><input value={f.str("notes")} onChange={f.s("notes")} /></Field>
    </FormModal>
  );
}

// ── transaction ─────────────────────────────────────────────────────────────

const NEEDS_ASSET = new Set(["buy", "sell", "dividend", "coupon", "split", "maturity", "contribution", "benefit", "loan_disbursement", "loan_payment", "write_off", "staking_reward", "airdrop", "rent"]);
const HAS_QTY = new Set(["buy", "sell", "split", "staking_reward", "airdrop", "contribution", "benefit", "maturity"]);
const HAS_TAX = new Set(["dividend", "interest", "coupon", "rent", "sell", "maturity", "benefit", "staking_reward"]);

export function TxForm({ tx, accountId, assetId, onClose, onSaved }: { tx?: Transaction; accountId?: number; assetId?: number; onClose: () => void; onSaved: () => void }) {
  const accounts = useApi<Account[]>("/accounts", { values: 0 });
  const cats = useApi<Category[]>("/budget/categories");
  const f = useForm({
    account_id: String(tx?.account_id ?? accountId ?? ""), asset_id: String(tx?.asset_id ?? assetId ?? ""), type: tx?.type ?? (assetId ? "buy" : "expense"),
    date: tx?.date ?? today(), quantity: tx?.quantity?.toString() ?? "", price: tx?.price?.toString() ?? "", amount: tx?.amount?.toString() ?? "",
    fee: tx?.fee ? String(tx.fee) : "", tax_withheld: tx?.tax_withheld ? String(tx.tax_withheld) : "", tax_withheld_foreign: tx?.tax_withheld_foreign ? String(tx.tax_withheld_foreign) : "",
    source_country: tx?.source_country ?? "", currency: tx?.currency ?? "", fx_rate: tx?.fx_rate?.toString() ?? "", description: tx?.description ?? "",
    counterparty: tx?.counterparty ?? "", category_id: String(tx?.category_id ?? ""), notes: tx?.notes ?? "", needs_review: tx?.needs_review ?? false,
  });
  const { v, s, str } = f;
  const assets = useApi<{ id: number; name: string; account_id: number }[]>(str("account_id") ? "/assets" : null, { account_id: str("account_id") });
  const t = str("type");
  const sub = useSubmit(async () => {
    const body = {
      ...clean({
        account_id: Number(str("account_id")), asset_id: str("asset_id") ? Number(str("asset_id")) : "", type: t, date: str("date"),
        quantity: str("quantity"), price: str("price"), amount: str("amount"), fee: str("fee"), tax_withheld: str("tax_withheld"),
        tax_withheld_foreign: str("tax_withheld_foreign"), source_country: str("source_country"), currency: str("currency"), fx_rate: str("fx_rate"),
      }),
      description: str("description"), counterparty: str("counterparty"), notes: str("notes"), category_id: str("category_id") || null, needs_review: !!v.needs_review,
    };
    if (tx) await api.put(`/transactions/${tx.id}`, body);
    else await api.post("/transactions", body);
    onSaved();
  });
  const accOpts: [number, string][] = (accounts.data ?? []).map((a) => [a.id, a.name]);
  return (
    <FormModal title={tx ? "Editar movimiento" : "Nuevo movimiento"} onClose={onClose} onSubmit={sub.run} busy={sub.busy} error={sub.error} wide>
      <div className="form-grid">
        <Field label="Cuenta"><Select required value={str("account_id")} onChange={s("account_id")} options={accOpts} empty="— Elige —" /></Field>
        <Field label="Tipo"><Select value={t} onChange={s("type")} options={TX_TYPES} /></Field>
        <Field label="Fecha"><input type="date" required value={str("date")} onChange={s("date")} /></Field>
        {(NEEDS_ASSET.has(t) || str("asset_id")) && (
          <Field label="Activo"><Select required={NEEDS_ASSET.has(t)} value={str("asset_id")} onChange={s("asset_id")} options={(assets.data ?? []).map((a) => [a.id, a.name] as [number, string])} empty="— Elige —" /></Field>
        )}
        {HAS_QTY.has(t) && <Field label={t === "split" ? "Ratio (nuevas/antiguas)" : "Cantidad"}><input type="number" step="any" value={str("quantity")} onChange={s("quantity")} /></Field>}
        {["buy", "sell"].includes(t) && <Field label="Precio por unidad"><input type="number" step="any" value={str("price")} onChange={s("price")} /></Field>}
        {t !== "split" && <Field label={t === "loan_payment" ? "Capital amortizado" : t === "balance_adjustment" ? "Nuevo saldo" : "Importe bruto"} help={["buy", "sell"].includes(t) ? "Vacío = cantidad × precio" : "Siempre positivo; el tipo indica el signo."}><input type="number" step="any" value={str("amount")} onChange={s("amount")} /></Field>}
        <Field label={t === "loan_payment" ? "Intereses de la cuota" : "Comisión"}><input type="number" step="any" value={str("fee")} onChange={s("fee")} /></Field>
        {HAS_TAX.has(t) && (
          <>
            <Field label="Retención en España"><input type="number" step="any" value={str("tax_withheld")} onChange={s("tax_withheld")} /></Field>
            <Field label="Retención en origen (extranjero)" help="Para la deducción por doble imposición."><input type="number" step="any" value={str("tax_withheld_foreign")} onChange={s("tax_withheld_foreign")} /></Field>
            <Field label="País de origen"><input value={str("source_country")} onChange={s("source_country")} maxLength={2} /></Field>
          </>
        )}
        <Field label="Divisa" help="Vacío = la de la cuenta (o del activo en compras/ventas)."><input value={str("currency")} onChange={s("currency")} maxLength={3} /></Field>
        <Field label="Tipo de cambio" help="Vacío = BCE del día."><input type="number" step="any" value={str("fx_rate")} onChange={s("fx_rate")} /></Field>
        {["income", "expense"].includes(t) && <Field label="Categoría"><Select value={str("category_id")} onChange={s("category_id")} options={(cats.data ?? []).filter((c) => c.kind === t || c.kind === "both").map((c) => [c.id, `${c.icon ?? ""} ${c.name}`] as [number, string])} empty="Sin categoría" /></Field>}
      </div>
      <div className="form-grid">
        <Field label="Descripción"><input value={str("description")} onChange={s("description")} /></Field>
        <Field label="Contraparte"><input value={str("counterparty")} onChange={s("counterparty")} /></Field>
        <Field label="Notas"><input value={str("notes")} onChange={s("notes")} /></Field>
      </div>
      <label className="inline-check"><input type="checkbox" checked={!!v.needs_review} onChange={s("needs_review")} /> Marcar para revisar</label>
    </FormModal>
  );
}

// ── transfer between own accounts / fund transfer / swap ────────────────────

export function TransferForm({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const accounts = useApi<Account[]>("/accounts", { values: 0 });
  const [mode, setMode] = useState<"cash" | "fund" | "swap">("cash");
  const f = useForm({ from_account_id: "", to_account_id: "", from_asset_id: "", to_asset_id: "", amount: "", amount_in: "", fee: "", date: today(), description: "", value: "", from_quantity: "", to_quantity: "", currency: "EUR" });
  const { s, str } = f;
  const assetsAll = useApi<{ id: number; name: string; kind: string; transfer_eligible: boolean }[]>("/assets");
  const sub = useSubmit(async () => {
    if (mode === "cash") {
      await api.post("/transactions/transfer", clean({ from_account_id: Number(str("from_account_id")), to_account_id: Number(str("to_account_id")), amount: str("amount"), amount_in: str("amount_in"), fee: str("fee"), date: str("date"), description: str("description") }));
    } else {
      await api.post(mode === "fund" ? "/transactions/fund-transfer" : "/transactions/swap", clean({ from_asset_id: Number(str("from_asset_id")), to_asset_id: Number(str("to_asset_id")), value: str("value"), from_quantity: str("from_quantity"), to_quantity: str("to_quantity"), fee: str("fee"), date: str("date"), currency: str("currency") }));
    }
    onSaved();
  });
  const accOpts: [number, string][] = (accounts.data ?? []).map((a) => [a.id, a.name]);
  const assetsOf = (pred: (a: { kind: string; transfer_eligible: boolean }) => boolean) => (assetsAll.data ?? []).filter(pred).map((a) => [a.id, a.name] as [number, string]);
  const opts = mode === "fund" ? assetsOf((a) => a.transfer_eligible) : assetsOf((a) => a.kind === "crypto");
  return (
    <FormModal title="Traspaso" onClose={onClose} onSubmit={sub.run} busy={sub.busy} error={sub.error}>
      <div className="seg">
        <button type="button" className={mode === "cash" ? "on" : ""} onClick={() => setMode("cash")}>Efectivo entre cuentas</button>
        <button type="button" className={mode === "fund" ? "on" : ""} onClick={() => setMode("fund")}>Traspaso entre fondos (sin tributar)</button>
        <button type="button" className={mode === "swap" ? "on" : ""} onClick={() => setMode("swap")}>Permuta cripto (tributa)</button>
      </div>
      {mode === "cash" ? (
        <div className="form-grid">
          <Field label="Desde"><Select required value={str("from_account_id")} onChange={s("from_account_id")} options={accOpts} empty="—" /></Field>
          <Field label="Hacia"><Select required value={str("to_account_id")} onChange={s("to_account_id")} options={accOpts} empty="—" /></Field>
          <Field label="Importe enviado"><input required type="number" step="any" value={str("amount")} onChange={s("amount")} /></Field>
          <Field label="Importe recibido" help="Solo si cambia la divisa."><input type="number" step="any" value={str("amount_in")} onChange={s("amount_in")} /></Field>
          <Field label="Comisión"><input type="number" step="any" value={str("fee")} onChange={s("fee")} /></Field>
          <Field label="Fecha"><input type="date" value={str("date")} onChange={s("date")} /></Field>
          <Field label="Descripción"><input value={str("description")} onChange={s("description")} /></Field>
        </div>
      ) : (
        <div className="form-grid">
          <Field label="Sale"><Select required value={str("from_asset_id")} onChange={s("from_asset_id")} options={opts} empty="—" /></Field>
          <Field label="Entra"><Select required value={str("to_asset_id")} onChange={s("to_asset_id")} options={opts} empty="—" /></Field>
          <Field label="Valor de la operación"><input required type="number" step="any" value={str("value")} onChange={s("value")} /></Field>
          <Field label="Divisa"><input value={str("currency")} onChange={s("currency")} maxLength={3} /></Field>
          <Field label="Unidades que salen"><input required={mode === "swap"} type="number" step="any" value={str("from_quantity")} onChange={s("from_quantity")} /></Field>
          <Field label="Unidades que entran"><input required type="number" step="any" value={str("to_quantity")} onChange={s("to_quantity")} /></Field>
          <Field label="Comisión"><input type="number" step="any" value={str("fee")} onChange={s("fee")} /></Field>
          <Field label="Fecha"><input type="date" value={str("date")} onChange={s("date")} /></Field>
        </div>
      )}
      {mode === "fund" && <Notice kind="info">El traspaso entre IIC difiere la tributación: el fondo destino hereda coste y antigüedad fiscal (art. 94 LIRPF).</Notice>}
      {mode === "swap" && <Notice>Una permuta entre criptomonedas es una ganancia o pérdida patrimonial en el IRPF aunque no pase por euros.</Notice>}
    </FormModal>
  );
}

// ── document upload ─────────────────────────────────────────────────────────

export function DocUpload({ defaults = {}, onClose, onSaved }: { defaults?: { category?: string; tax_year?: number; account_id?: number; asset_id?: number; checklist_key?: string; title?: string; user_id?: number }; onClose: () => void; onSaved: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const f = useForm({ title: defaults.title ?? "", category: defaults.category ?? "tax_certificate", tax_year: defaults.tax_year ? String(defaults.tax_year) : "", notes: "" });
  const sub = useSubmit(async () => {
    if (!file) throw new Error("Elige un archivo");
    await api.upload("/documents", {
      file, title: f.str("title") || file.name, category: f.str("category"), tax_year: f.str("tax_year") || undefined, notes: f.str("notes") || undefined,
      account_id: defaults.account_id ? String(defaults.account_id) : undefined, asset_id: defaults.asset_id ? String(defaults.asset_id) : undefined,
      checklist_key: defaults.checklist_key, user_id: defaults.user_id ? String(defaults.user_id) : undefined,
    });
    onSaved();
  });
  return (
    <FormModal title="Subir documento" onClose={onClose} onSubmit={sub.run} busy={sub.busy} error={sub.error} submitLabel="Subir">
      <div className="drop">
        <input type="file" accept=".pdf,.png,.jpg,.jpeg,.csv,.xlsx,.xls,.txt,.n43,.json" onChange={(e) => setFile(e.target.files?.[0] ?? null)} aria-label="Archivo" />
        <div className="small">PDF, imagen, CSV/Excel. Se guarda cifrado en el servidor.</div>
      </div>
      <div className="form-grid">
        <Field label="Título"><input value={f.str("title")} onChange={f.s("title")} placeholder={file?.name} /></Field>
        <Field label="Categoría"><Select value={f.str("category")} onChange={f.s("category")} options={DOC_CATEGORIES} /></Field>
        <Field label="Ejercicio fiscal"><input type="number" value={f.str("tax_year")} onChange={f.s("tax_year")} /></Field>
      </div>
      <Field label="Notas"><input value={f.str("notes")} onChange={f.s("notes")} /></Field>
    </FormModal>
  );
}

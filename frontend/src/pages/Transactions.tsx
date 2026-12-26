import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { usePrefs } from "../lib/prefs";
import { date } from "../lib/format";
import { label, TX_TYPES } from "../lib/labels";
import type { Account, Category, ListResp, Transaction } from "../lib/types";
import { TransferForm, TxForm } from "../components/forms";
import { Badge, Card, Empty, ErrorBox, Field, Loading, Money, PageHeader, Select } from "../components/ui";

const PAGE = 50;
const OUTFLOW = new Set(["withdrawal", "expense", "transfer_out", "buy", "fee", "tax", "fund_transfer_out", "swap_out", "contribution", "loan_payment", "write_off"]);

export interface TxFilters { account_id?: number | string; asset_id?: number; type?: string; from?: string; to?: string; q?: string; needs_review?: number; uncategorized?: number; category_id?: string }

export function TxTable({ filters, compact }: { filters: TxFilters; compact?: boolean }) {
  const t = useT();
  const { locale } = usePrefs();
  const [offset, setOffset] = useState(0);
  const list = useApi<ListResp<Transaction>>("/transactions", { ...filters, limit: PAGE, offset } as Record<string, string | number | undefined>);
  const cats = useApi<Category[]>("/budget/categories");
  const accounts = useApi<Account[]>("/accounts", { values: 0 });
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [edit, setEdit] = useState<Transaction | null>(null);
  const [bulkCat, setBulkCat] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const catName = new Map((cats.data ?? []).map((c) => [c.id, `${c.icon ?? ""} ${c.name}`]));
  const accName = new Map((accounts.data ?? []).map((a) => [a.id, a.name]));

  const bulk = async (action: string) => {
    if (action === "delete" && !window.confirm(`¿Eliminar ${sel.size} movimientos?`)) return;
    setErr(null);
    try {
      await api.post("/transactions/bulk", { ids: [...sel], action, category_id: bulkCat || null });
      setSel(new Set());
      list.reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const del = async (tx: Transaction) => {
    const linked = tx.link_id ? window.confirm("Este movimiento está enlazado (traspaso/permuta). ¿Eliminar también su contrapartida? Cancelar = solo este.") : true;
    if (!tx.link_id && !window.confirm("¿Eliminar el movimiento?")) return;
    try {
      await api.del(`/transactions/${tx.id}`, { linked: linked ? 1 : 0 });
      list.reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  if (list.error) return <ErrorBox error={list.error} onRetry={list.reload} />;
  if (!list.data) return <Loading />;
  const { items, total } = list.data;
  const toggle = (id: number) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  return (
    <div>
      <ErrorBox error={err} />
      {sel.size > 0 && (
        <div className="row" style={{ marginBottom: 8 }}>
          <b>{sel.size} seleccionados</b>
          <Select value={bulkCat} onChange={setBulkCat} options={(cats.data ?? []).map((c) => [c.id, `${c.icon ?? ""} ${c.name}`] as [number, string])} empty="Sin categoría" style={{ width: 200 }} />
          <button className="small" onClick={() => bulk("categorize")}>Categorizar</button>
          <button className="small" onClick={() => bulk("reviewed")}>Marcar revisados</button>
          <button className="small danger" onClick={() => bulk("delete")}>{t("Eliminar")}</button>
        </div>
      )}
      {!items.length ? <Empty>No hay movimientos con estos filtros.</Empty> : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th><input type="checkbox" aria-label="Seleccionar todos" checked={items.every((i) => sel.has(i.id))} onChange={(e) => setSel(e.target.checked ? new Set(items.map((i) => i.id)) : new Set())} /></th>
                <th>{t("Fecha")}</th>
                {!compact && <th>{t("Cuenta")}</th>}
                <th>{t("Tipo")}</th>
                <th>{t("Descripción")}</th>
                <th>{t("Categoría")}</th>
                <th className="num">{t("Importe")}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {items.map((x) => (
                <tr key={x.id}>
                  <td><input type="checkbox" aria-label="Seleccionar" checked={sel.has(x.id)} onChange={() => toggle(x.id)} /></td>
                  <td className="nowrap">{date(x.date, locale)}</td>
                  {!compact && <td><Link to={`/accounts/${x.account_id}`}>{accName.get(x.account_id) ?? x.account_id}</Link></td>}
                  <td className="nowrap">{label(TX_TYPES, x.type)} {x.link_id && <Badge title="Enlazado">⇄</Badge>} {x.needs_review && <Badge>revisar</Badge>}</td>
                  <td>
                    {x.asset_id && <Link to={`/assets/${x.asset_id}`}>{x.asset_name}</Link>} {x.description}
                    {x.counterparty && <div className="small muted">{x.counterparty}</div>}
                    {x.quantity !== null && <div className="small muted">{x.quantity} × {x.price ?? "—"}</div>}
                  </td>
                  <td className="small">{x.category_id ? catName.get(x.category_id) : ""}</td>
                  <td className="num">
                    <Money v={OUTFLOW.has(x.type) ? -x.amount : x.amount} ccy={x.currency} colored />
                    {(x.fee > 0 || x.tax_withheld > 0 || x.tax_withheld_foreign > 0) && (
                      <div className="small muted">{x.fee > 0 && <>com. <Money v={x.fee} ccy={x.currency} /> </>}{(x.tax_withheld > 0 || x.tax_withheld_foreign > 0) && <>ret. <Money v={x.tax_withheld + x.tax_withheld_foreign} ccy={x.currency} /></>}</div>
                    )}
                  </td>
                  <td className="actions">
                    <button className="small" onClick={() => setEdit(x)}>{t("Editar")}</button>
                    <button className="small danger" onClick={() => del(x)} aria-label="Eliminar">✕</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="row" style={{ justifyContent: "space-between", marginTop: 8 }}>
        <span className="small muted">{total} movimientos · {offset + 1}–{Math.min(offset + PAGE, total)}</span>
        <span className="row">
          <button className="small" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>← Anterior</button>
          <button className="small" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Siguiente →</button>
        </span>
      </div>
      {edit && <TxForm tx={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); list.reload(); }} />}
    </div>
  );
}

export default function Transactions() {
  const t = useT();
  const accounts = useApi<Account[]>("/accounts", { values: 0 });
  const cats = useApi<Category[]>("/budget/categories");
  const [f, setF] = useState<TxFilters>({});
  const [draft, setDraft] = useState<TxFilters>({});
  const [modal, setModal] = useState<"" | "tx" | "transfer">("");
  const [key, setKey] = useState(0);
  const set = (k: keyof TxFilters) => (v: string | number | undefined) => setDraft((o) => ({ ...o, [k]: v || undefined }));

  return (
    <>
      <PageHeader title={t("Movimientos")} sub="Todos los movimientos de todas las cuentas." actions={<>
        <button onClick={() => setModal("transfer")}>⇄ Traspaso</button>
        <button className="primary" onClick={() => setModal("tx")}>+ Movimiento</button>
      </>} />
      <Card>
        <form className="form-grid" onSubmit={(e) => { e.preventDefault(); setF(draft); }}>
          <Field label={t("Buscar")}><input value={draft.q ?? ""} onChange={(e) => set("q")(e.target.value)} placeholder="Descripción, contraparte…" /></Field>
          <Field label={t("Cuenta")}><Select value={draft.account_id as string} onChange={set("account_id")} options={(accounts.data ?? []).map((a) => [a.id, a.name] as [number, string])} empty="Todas" /></Field>
          <Field label={t("Tipo")}><Select value={draft.type} onChange={set("type")} options={TX_TYPES} empty="Todos" /></Field>
          <Field label={t("Categoría")}><Select value={draft.category_id} onChange={set("category_id")} options={(cats.data ?? []).map((c) => [c.id, c.name] as [number, string])} empty="Todas" /></Field>
          <Field label="Desde"><input type="date" value={draft.from ?? ""} onChange={(e) => set("from")(e.target.value)} /></Field>
          <Field label="Hasta"><input type="date" value={draft.to ?? ""} onChange={(e) => set("to")(e.target.value)} /></Field>
          <div className="field"><span>&nbsp;</span>
            <div className="row">
              <label className="inline-check small"><input type="checkbox" checked={!!draft.needs_review} onChange={(e) => set("needs_review")(e.target.checked ? 1 : undefined)} /> Por revisar</label>
              <label className="inline-check small"><input type="checkbox" checked={!!draft.uncategorized} onChange={(e) => set("uncategorized")(e.target.checked ? 1 : undefined)} /> Sin categoría</label>
            </div>
          </div>
          <div className="field"><span>&nbsp;</span><div className="row"><button className="primary">Filtrar</button><button type="button" onClick={() => { setDraft({}); setF({}); }}>Limpiar</button></div></div>
        </form>
      </Card>
      <div style={{ height: 14 }} />
      <Card>
        <TxTable key={`${key}-${JSON.stringify(f)}`} filters={f} />
      </Card>
      {modal === "tx" && <TxForm onClose={() => setModal("")} onSaved={() => { setModal(""); setKey((k) => k + 1); }} />}
      {modal === "transfer" && <TransferForm onClose={() => setModal("")} onSaved={() => { setModal(""); setKey((k) => k + 1); }} />}
    </>
  );
}

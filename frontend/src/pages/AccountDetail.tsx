import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { useViewQuery } from "../lib/prefs";
import { ACCOUNT_TYPES, label } from "../lib/labels";
import type { Account, CashRow, Holding } from "../lib/types";
import { AccountForm, AssetWizard, DocUpload, TxForm } from "../components/forms";
import { Async, Card, ErrorBox, KV, Money, Notice, PageHeader, Table } from "../components/ui";
import { holdingCols } from "./Dashboard";
import { TxTable } from "./Transactions";

type Detail = Account & { holdings: Holding[]; cash_rows: CashRow[] };

export default function AccountDetail() {
  const { id } = useParams();
  const t = useT();
  const nav = useNavigate();
  const q = useViewQuery();
  const acc = useApi<Detail>(`/accounts/${id}`, q);
  const [modal, setModal] = useState<"" | "edit" | "asset" | "tx" | "doc">("");
  const [err, setErr] = useState<string | null>(null);
  const [txKey, setTxKey] = useState(0);

  const remove = async (a: Detail) => {
    if (!window.confirm(`¿Eliminar la cuenta «${a.name}»? Si tiene movimientos se borrarán también.`)) return;
    try {
      await api.del(`/accounts/${a.id}`, { force: 1 });
      nav("/accounts");
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const done = () => { setModal(""); acc.reload(); setTxKey((k) => k + 1); };

  return (
    <Async state={acc}>
      {(a) => (
        <>
          <PageHeader
            title={a.name}
            sub={`${label(ACCOUNT_TYPES, a.type)}${a.institution ? ` · ${a.institution}` : ""} · ${a.country} · ${a.currency}`}
            actions={<>
              <button onClick={() => setModal("tx")}>+ Movimiento</button>
              <button onClick={() => setModal("asset")}>+ Activo</button>
              <button onClick={() => setModal("doc")}>⤒ Documento</button>
              <button onClick={() => setModal("edit")}>{t("Editar")}</button>
              <button className="danger" onClick={() => remove(a)}>{t("Eliminar")}</button>
            </>}
          />
          <ErrorBox error={err} />
          {Array.isArray(a.params?.exchange_discrepancies) && (a.params.exchange_discrepancies as unknown[]).length > 0 && (
            <Notice>La última sincronización del exchange encontró diferencias de saldo que no se han convertido en ventas. Revísalas en Conexiones.</Notice>
          )}
          <div className="grid cols-3" style={{ marginBottom: 14 }}>
            <Card title={t("Valor")}><div className="stat"><div className="value"><Money v={a.value_base} /></div></div></Card>
            <Card title="Efectivo">
              {a.cash_rows.length ? <KV items={a.cash_rows.map((c) => [c.currency, <Money key={c.currency} v={c.balance} ccy={c.currency} />])} /> : <span className="muted">{a.track_cash ? "Sin saldo" : "Esta cuenta no lleva saldo de efectivo"}</span>}
            </Card>
            <Card title="Datos">
              <KV items={[
                ["IBAN", a.iban_masked ?? "—"],
                ["TAE", a.params?.tae ? `${a.params.tae} %` : "—"],
                ["Multidivisa", a.params?.multi_currency ? "Sí" : "No"],
                ["Titulares", a.owners.map((o) => `#${o.user_id} (${Math.round(o.share * 100)} %)`).join(", ") || "—"],
              ]} />
            </Card>
          </div>
          {a.holdings.length > 0 && (
            <Card title={t("Posiciones")} className="" >
              <Table rows={a.holdings} cols={holdingCols(t)} rowKey={(r) => r.asset_id} initialSort={{ key: "value_base", desc: true }} />
            </Card>
          )}
          <div style={{ height: 14 }} />
          <Card title={t("Movimientos")}>
            <TxTable key={txKey} filters={{ account_id: a.id }} compact />
          </Card>
          {a.notes && <Card title="Notas"><p>{a.notes}</p></Card>}
          {modal === "edit" && <AccountForm account={a} onClose={() => setModal("")} onSaved={done} />}
          {modal === "asset" && <AssetWizard accountId={a.id} onClose={() => setModal("")} onSaved={(aid) => nav(`/assets/${aid}`)} />}
          {modal === "tx" && <TxForm accountId={a.id} onClose={() => setModal("")} onSaved={done} />}
          {modal === "doc" && <DocUpload defaults={{ account_id: a.id, category: "statement" }} onClose={() => setModal("")} onSaved={done} />}
        </>
      )}
    </Async>
  );
}

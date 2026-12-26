import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { ACCOUNT_TYPES, label } from "../lib/labels";
import type { Account } from "../lib/types";
import { AccountForm, AssetWizard, TransferForm } from "../components/forms";
import { Async, Badge, Card, Empty, Money, PageHeader, Table } from "../components/ui";

const GROUPS: [string, string[]][] = [
  ["Cuentas bancarias y efectivo", ["checking", "savings", "cash"]],
  ["Inversión", ["broker", "fund_platform", "crypto_exchange", "crypto_wallet", "crowdlending"]],
  ["Previsión y seguros", ["pension", "insurance"]],
  ["Bienes", ["real_estate", "other"]],
  ["Deudas", ["loan", "credit_card"]],
];

export default function Accounts() {
  const t = useT();
  const nav = useNavigate();
  const [showArchived, setShowArchived] = useState(false);
  const accounts = useApi<Account[]>("/accounts", { archived: showArchived ? 1 : undefined });
  const [modal, setModal] = useState<"" | "account" | "asset" | "transfer">("");

  return (
    <>
      <PageHeader
        title={t("Cuentas")}
        sub="Todo lo que tienes y debes, agrupado por cuenta o contenedor."
        actions={<>
          <label className="inline-check small"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} /> Mostrar archivadas</label>
          <button onClick={() => setModal("transfer")}>⇄ Traspaso</button>
          <button onClick={() => setModal("asset")}>+ Activo / deuda</button>
          <button className="primary" onClick={() => setModal("account")}>+ Cuenta</button>
        </>}
      />
      <Async state={accounts}>
        {(list) => {
          const shown = list.filter((a) => showArchived || !a.archived);
          if (!shown.length) return <Card><Empty>Aún no hay cuentas. Crea la primera: tu cuenta corriente, por ejemplo.</Empty></Card>;
          return (
            <div className="stack" style={{ gap: 14 }}>
              {GROUPS.map(([g, types]) => {
                const rows = shown.filter((a) => types.includes(a.type));
                if (!rows.length) return null;
                const total = rows.reduce((s, a) => s + (a.value_base ?? 0), 0);
                return (
                  <Card key={g} title={g} tools={<b><Money v={total} /></b>}>
                    <Table rows={rows} rowKey={(a) => a.id} onRow={(a) => nav(`/accounts/${a.id}`)} cols={[
                      { key: "name", label: t("Nombre"), sort: (a) => a.name, render: (a) => (
                        <span><Link to={`/accounts/${a.id}`}>{a.name}</Link> {a.archived && <Badge>archivada</Badge>}
                          <div className="small muted">{label(ACCOUNT_TYPES, a.type)}{a.iban_masked ? ` · ${a.iban_masked}` : ""}</div></span>
                      ) },
                      { key: "institution", label: t("Entidad"), render: (a) => a.institution ?? "—" },
                      { key: "country", label: t("País"), render: (a) => <>{a.country} {a.country !== "ES" && <Badge title="Puede contar para el modelo 720/721">extranjero</Badge>}</> },
                      { key: "currency", label: t("Divisa") },
                      { key: "assets_count", label: "Activos", num: true, render: (a) => a.assets_count ?? 0 },
                      { key: "cash", label: "Efectivo", num: true, render: (a) => Object.entries(a.cash ?? {}).map(([c, v]) => <div key={c}><Money v={v} ccy={c} /></div>) },
                      { key: "value_base", label: t("Valor"), num: true, sort: (a) => a.value_base ?? 0, render: (a) => <Money v={a.value_base} /> },
                    ]} />
                  </Card>
                );
              })}
            </div>
          );
        }}
      </Async>
      {modal === "account" && <AccountForm onClose={() => setModal("")} onSaved={() => { setModal(""); accounts.reload(); }} />}
      {modal === "asset" && <AssetWizard onClose={() => setModal("")} onSaved={(id) => nav(`/assets/${id}`)} />}
      {modal === "transfer" && <TransferForm onClose={() => setModal("")} onSaved={() => { setModal(""); accounts.reload(); }} />}
    </>
  );
}

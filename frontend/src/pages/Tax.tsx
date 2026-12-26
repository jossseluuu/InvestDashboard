// Fiscalidad (España, régimen común): informe del ejercicio, Renta, transmisiones FIFO, rendimientos,
// modelos 720/721, Patrimonio, checklist documental con subida de justificantes, compensaciones, perfil y herramientas.
import { ReactNode, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, download } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useAuth } from "../lib/auth";
import { useT } from "../lib/i18n";
import { usePrefs } from "../lib/prefs";
import { date } from "../lib/format";
import { label, TX_TYPES } from "../lib/labels";
import type { ChecklistItem, Household, TaxReport } from "../lib/types";
import { DocUpload } from "../components/forms";
import { Async, Badge, Card, Disclaimer, Empty, ErrorBox, Field, KV, Money, Notice, PageHeader, Pct, Progress, Select, Stat, Status, Table, Tabs } from "../components/ui";

type Tab = "summary" | "renta" | "disposals" | "income" | "models" | "wealth" | "checklist" | "carry" | "profile" | "tools";

interface Years { rules_years: number[]; active_years: number[]; current: number; disclaimer: string }
interface Renta { year: number; report: TaxReport; sections: { apartado: string; casilla: string | null; amount?: number; computable?: number; cost?: number; proceeds?: number; count?: number }[]; withholdings: number; disclaimer: string }
interface ModelRow { category: string; detail: Record<string, number | { dec31: number; q4_avg: number }>; last_declared: number | null; must_file: boolean; reason: string; total: number }
interface Models { "720": { rows: ModelRow[]; must_file: boolean; deadline: string }; "721": { rows: ModelRow[]; must_file: boolean; deadline: string }; notes: string[]; disclaimer: string }
interface Wealth { base_imponible: number; base_liquidable: number; bonus_pct: number; cuota_ip: number; cuota_ip_state_scale: number; cuota_solidaridad: number; debts: number; exempt_assets: number; exempt_minimum: number; gross_assets: number; habitual_home_exempt: number; must_file_714: boolean; note: string; valuation_note: string; disclaimer: string }
interface Carry { id: number; origin_year: number; kind: "gp" | "rcm"; amount: number; notes: string | null }
interface Filing { id: number; model: string; year: number; category: string; declared_value: number }
interface Harvest { year: number; realized_gains_ytd: number; realized_losses_ytd: number; rcm_ytd: number; candidates: { asset_id: number; name: string; kind: string; unrealized: number; value: number; wash_sale_window_months: number; fund_transfer_alternative: boolean }[]; note: string; disclaimer: string }

const CAT_720: Record<string, string> = { accounts: "Cuentas en el extranjero", securities: "Valores, fondos y seguros en el extranjero", real_estate: "Inmuebles en el extranjero", crypto: "Monedas virtuales custodiadas en el extranjero" };
const GP_CAT: Record<string, string> = { gp: "Ganancia/pérdida patrimonial", rcm: "Rendimiento del capital mobiliario" };

export default function Tax() {
  const t = useT();
  const { user } = useAuth();
  const hh = useApi<Household>("/auth/household");
  const years = useApi<Years>("/tax/years");
  const [year, setYear] = useState<number | null>(null);
  const [taxpayer, setTaxpayer] = useState<string>("");
  const [tab, setTab] = useState<Tab>("summary");
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (years.data && year === null) setYear(years.data.current - 1);
  }, [years.data, year]);

  const tq = { year: year ?? undefined, user_id: taxpayer || undefined };
  const isOwner = user?.role === "owner";
  const yearOpts: [number, string][] = Array.from(new Set([...(years.data?.active_years ?? []), ...(years.data?.rules_years ?? []), (years.data?.current ?? new Date().getFullYear())]))
    .sort((a, b) => b - a).map((y) => [y, `Ejercicio ${y}${y === years.data?.current ? " (en curso)" : ""}`]);

  const dl = async (kind: "pdf" | "csv") => {
    setErr(null);
    try {
      if (kind === "pdf") await download("/reports/tax.pdf", tq, { open: true });
      else await download("/tax/export.csv", tq);
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  if (year === null) return <Async state={years}>{() => null}</Async>;
  return (
    <>
      <PageHeader
        title={t("Fiscalidad")}
        sub="Preparación de la Renta (base del ahorro), modelos 720/721, Patrimonio y archivo documental. España, régimen común."
        actions={<>
          {isOwner && (hh.data?.members.length ?? 0) > 1 && (
            <Select value={taxpayer} onChange={setTaxpayer} options={(hh.data?.members ?? []).map((m) => [m.id, m.display_name] as [number, string])} empty={`${user?.display_name} (yo)`} style={{ width: 180 }} aria-label="Contribuyente" />
          )}
          <Select value={year} onChange={(v) => setYear(Number(v))} options={yearOpts} style={{ width: 200 }} aria-label={t("Año")} />
          <button onClick={() => dl("pdf")}>📄 Informe fiscal PDF</button>
          <button onClick={() => dl("csv")}>⤓ CSV para gestoría</button>
        </>}
      />
      <ErrorBox error={err} />
      {user?.tax_residence && user.tax_residence !== "ES-common" && !taxpayer && (
        <Notice>Tu residencia fiscal ({user.tax_residence}) no es territorio común: las escalas y reglas forales no están implementadas; usa estas cifras solo como registro.</Notice>
      )}
      <Tabs<Tab> value={tab} onChange={setTab} tabs={[
        ["summary", "Resumen"], ["renta", t("Renta (ahorro)")], ["disposals", t("Transmisiones")], ["income", t("Rendimientos")],
        ["models", t("Modelos 720/721")], ["wealth", t("Patrimonio e ISGF")], ["checklist", t("Checklist")], ["carry", t("Compensaciones")],
        ["profile", "Perfil fiscal"], ["tools", "Herramientas"],
      ]} />
      {tab === "summary" && <Summary q={tq} />}
      {tab === "renta" && <RentaTab q={tq} />}
      {tab === "disposals" && <Disposals q={tq} />}
      {tab === "income" && <IncomeRows q={tq} />}
      {tab === "models" && <ModelsTab q={tq} year={year} />}
      {tab === "wealth" && <WealthTab q={tq} />}
      {tab === "checklist" && <Checklist q={tq} year={year} />}
      {tab === "carry" && <Carryforwards q={tq} />}
      {tab === "profile" && <Profile q={tq} />}
      {tab === "tools" && <Tools q={tq} />}
      {years.data && <Disclaimer>{years.data.disclaimer}</Disclaimer>}
    </>
  );
}

type Q = { year?: number; user_id?: string };

function useReport(q: Q) {
  return useApi<TaxReport & { disclaimer: string }>("/tax/report", q);
}

function E({ v, colored }: { v: number | null | undefined; colored?: boolean }) {
  return <Money v={v} ccy="EUR" colored={colored} />;
}

function Summary({ q }: { q: Q }) {
  const r = useReport(q);
  return (
    <Async state={r}>
      {(d) => {
        const comp = d.compensation as { rcm_after?: number; gp_after?: number; carryforwards_used?: { origin_year: number; kind: string; amount: number }[]; carryforwards_out?: { origin_year: number; kind: string; amount: number }[]; log?: string[] };
        return (
          <div className="stack" style={{ gap: 14 }}>
            {!d.rules.verified && <Notice>Los parámetros fiscales de {d.rules.rules_year} no están marcados como verificados contra el BOE; revísalos antes de presentar.</Notice>}
            {d.warnings.length > 0 && <Notice><b>Revisa antes de presentar:</b><ul style={{ margin: "4px 0 0 18px", padding: 0 }}>{d.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul></Notice>}
            <div className="grid cols-4">
              <Stat label="Base liquidable del ahorro" value={<E v={d.base_ahorro} />} />
              <Stat label="Cuota estimada (ahorro)" value={<E v={d.cuota_ahorro} />} delta={<span className="muted">tipo medio <Pct v={d.average_rate_pct} /></span>} />
              <Stat label="Retenciones ya practicadas" value={<E v={d.withholdings} />} delta={<span className="muted">+ deducción doble imposición <E v={d.double_taxation.deduction} /></span>} />
              <Stat label={d.result_estimate >= 0 ? "A pagar (parte ahorro, estimado)" : "A devolver (parte ahorro, estimado)"} value={<E v={Math.abs(d.result_estimate)} />} />
            </div>
            <div className="grid cols-3">
              <Card title="Rendimientos del capital mobiliario">
                <KV items={[["Intereses", <E key="i" v={d.rcm.interest} />], ["Dividendos", <E key="d" v={d.rcm.dividends} />], ["Transmisión/amortización de activos financieros", <E key="t" v={d.rcm.transmission} />], ["Gastos deducibles", <E key="g" v={-d.rcm.deductible_expenses} />], [<b key="n">RCM neto</b>, <b key="nv"><E v={d.rcm.net} colored /></b>]]} />
              </Card>
              <Card title="Ganancias y pérdidas patrimoniales">
                <KV items={[["Ganancias", <E key="g" v={d.gp.gains} />], ["Pérdidas", <E key="p" v={-d.gp.losses} />], ["Pérdidas diferidas este año (antiaplicación)", <E key="df" v={d.gp.deferred_this_year} />], ["Pérdidas liberadas este año", <E key="l" v={d.gp.released_this_year} />], [<b key="n">Saldo neto</b>, <b key="nv"><E v={d.gp.net} colored /></b>]]} />
                {d.gp.pending_deferred_total > 0 && <p className="small muted">Pérdidas pendientes de liberar: <E v={d.gp.pending_deferred_total} /></p>}
              </Card>
              <Card title="Integración y compensación (art. 49 LIRPF)">
                <KV items={[["RCM tras compensar", <E key="r" v={comp.rcm_after} />], ["G/P tras compensar", <E key="g" v={comp.gp_after} />], ["Base del ahorro", <E key="b" v={d.base_ahorro} />]]} />
                {!!comp.carryforwards_used?.length && <p className="small">Aplicados de años anteriores: {comp.carryforwards_used.map((c) => `${c.origin_year} ${GP_CAT[c.kind] ?? c.kind}: ${c.amount.toFixed(2)} €`).join("; ")}</p>}
                {!!comp.carryforwards_out?.length && <p className="small">Pendiente para los 4 años siguientes: {comp.carryforwards_out.map((c) => `${c.origin_year} ${c.kind}: ${c.amount.toFixed(2)} €`).join("; ")}</p>}
                {comp.log?.map((l, i) => <div key={i} className="small muted">· {l}</div>)}
              </Card>
            </div>
            <div className="grid cols-2">
              <Card title="Doble imposición internacional">
                <Table rows={d.double_taxation.rows} rowKey={(r, i) => `${r.date}-${i}`} empty="Sin rentas con retención en origen." cols={[
                  { key: "name", label: "Origen", render: (r) => <>{r.name}<div className="small muted">{r.country} · tope convenio {r.treaty_rate} %</div></> },
                  { key: "gross", label: "Bruto", num: true, render: (r) => <E v={r.gross} /> },
                  { key: "withheld_foreign", label: "Retenido fuera", num: true, render: (r) => <E v={r.withheld_foreign} /> },
                  { key: "treaty_cap", label: "Tope del convenio", num: true, render: (r) => <E v={r.treaty_cap} /> },
                  { key: "recoverable_abroad", label: "Reclamable en origen", num: true, render: (r) => <E v={r.recoverable_abroad} /> },
                ]} />
                {d.double_taxation.recoverable_abroad > 0 && <Notice kind="info">Puedes reclamar <E v={d.double_taxation.recoverable_abroad} /> a la administración del país de origen (exceso sobre el convenio).</Notice>}
              </Card>
              <Card title="Otras partidas (base general, para tener a mano)">
                <KV items={[
                  ["Aportaciones a planes de pensiones", <E key="a" v={d.general_base_items.pension_contributions} />],
                  ["Límite de reducción aplicable", <E key="l" v={d.general_base_items.pension_limit} />],
                  ["Reducción en base general", <E key="r" v={d.general_base_items.pension_reduction} />],
                  ["Ahorro fiscal estimado por el plan", <E key="s" v={d.general_base_items.pension_estimated_saving} />],
                  ["Prestaciones de planes cobradas (rend. trabajo)", <E key="b" v={d.general_base_items.pension_benefits} />],
                  ["Alquileres: ingresos íntegros", <E key="rg" v={d.general_base_items.rent_gross} />],
                  ["Alquileres: gastos", <E key="re" v={d.general_base_items.rent_expenses} />],
                  [`Alquileres: reducción ${d.general_base_items.rent_reduction_pct} %`, <E key="rr" v={d.general_base_items.rent_taxable} />],
                  ["G/P sin transmisión (base general)", <E key="gp" v={d.general_base_items.gp_no_transmission} />],
                ]} />
                <p className="small muted">El ahorro del plan usa el tipo marginal de tu Perfil fiscal.</p>
              </Card>
            </div>
            <Card title="Fuentes normativas">
              <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>{d.rules.sources.map((s) => <li key={s}>{/^https?:/.test(s) ? <a href={s} target="_blank" rel="noreferrer">{s}</a> : s}</li>)}</ul>
            </Card>
          </div>
        );
      }}
    </Async>
  );
}

function RentaTab({ q }: { q: Q }) {
  const r = useApi<Renta>("/tax/renta", q);
  return (
    <Async state={r}>
      {(d) => (
        <Card title={`Dónde va cada importe en Renta Web ${d.year}`} hint="Orientativo: la numeración de casillas cambia entre campañas.">
          <Table rows={d.sections} rowKey={(s, i) => `${s.apartado}-${i}`} cols={[
            { key: "apartado", label: "Apartado" },
            { key: "casilla", label: "Casilla", render: (s) => (s.casilla ? <code>{s.casilla}</code> : <span className="muted">ver apartado</span>) },
            { key: "detail", label: "Valor transmisión / adquisición", num: true, render: (s) => (s.proceeds !== undefined ? <>{s.count} op. · <E v={s.proceeds} /> / <E v={s.cost} /></> : "") },
            { key: "amount", label: "Importe", num: true, render: (s) => <b><E v={s.amount ?? s.computable} /></b> },
          ]} />
          <p className="small" style={{ marginTop: 8 }}>Retenciones a consignar: <b><E v={d.withholdings} /></b>. Contrasta siempre con los datos fiscales de la AEAT: si difieren, corrige el dato de la AEAT en Renta Web con estos justificantes.</p>
          <Disclaimer>{d.disclaimer}</Disclaimer>
        </Card>
      )}
    </Async>
  );
}

function Disposals({ q }: { q: Q }) {
  const r = useReport(q);
  const { locale } = usePrefs();
  return (
    <Async state={r}>
      {(d) => (
        <div className="stack" style={{ gap: 14 }}>
          <Card title={`Transmisiones ${d.year} (FIFO, en euros)`} hint={`${d.disposals.length} operaciones`}>
            <Table rows={d.disposals} rowKey={(x, i) => `${x.key}-${x.date}-${i}`} cols={[
              { key: "date", label: "Fecha", sort: (x) => x.date, render: (x) => date(x.date, locale) },
              { key: "name", label: "Valor", render: (x) => <>{x.name} {x.needs_review && <Badge>revisar coste</Badge>}<div className="small muted">{x.account_name} · {x.category}</div></> },
              { key: "qty", label: "Cantidad", num: true, render: (x) => x.qty.toLocaleString(locale, { maximumFractionDigits: 8 }) },
              { key: "proceeds_eur", label: "V. transmisión", num: true, render: (x) => <E v={x.proceeds_eur} /> },
              { key: "cost_eur", label: "V. adquisición", num: true, render: (x) => <E v={x.cost_eur} /> },
              { key: "gain_eur", label: "Resultado", num: true, sort: (x) => x.gain_eur, render: (x) => <E v={x.gain_eur} colored /> },
              { key: "deferred_loss", label: "Diferida", num: true, render: (x) => (x.deferred_loss ? <E v={x.deferred_loss} /> : "—") },
              { key: "computable_gain", label: "Computable", num: true, render: (x) => <b><E v={x.computable_gain} colored /></b> },
              { key: "note", label: "Nota", render: (x) => <span className="small">{x.note}</span> },
            ]} empty="Sin transmisiones en el ejercicio." />
          </Card>
          <Card title="Lotes abiertos (base de coste fiscal pendiente)">
            <Table rows={d.open_lots} rowKey={(x, i) => `${x.key}-${i}`} cols={[
              { key: "name", label: "Valor", render: (x) => <>{x.name} {x.needs_review && <Badge>revisar</Badge>}</> },
              { key: "acq_date", label: "Adquisición", sort: (x) => x.acq_date, render: (x) => date(x.acq_date, locale) },
              { key: "qty", label: "Cantidad", num: true, render: (x) => x.qty.toLocaleString(locale, { maximumFractionDigits: 8 }) },
              { key: "cost_eur", label: "Coste €", num: true, render: (x) => <E v={x.cost_eur} /> },
              { key: "deferred_loss", label: "Pérdida diferida asignada", num: true, render: (x) => (x.deferred_loss ? <E v={x.deferred_loss} /> : "—") },
            ]} />
          </Card>
        </div>
      )}
    </Async>
  );
}

function IncomeRows({ q }: { q: Q }) {
  const r = useReport(q);
  const { locale } = usePrefs();
  return (
    <Async state={r}>
      {(d) => (
        <Card title={`Rendimientos ${d.year}`}>
          <Table rows={d.income_rows} rowKey={(x, i) => `${x.date}-${i}`} cols={[
            { key: "date", label: "Fecha", sort: (x) => x.date, render: (x) => date(x.date, locale) },
            { key: "type", label: "Tipo", render: (x) => label(TX_TYPES, x.type) },
            { key: "name", label: "Origen", render: (x) => <>{x.name}<div className="small muted">{x.account}{x.country ? ` · ${x.country}` : ""}</div></> },
            { key: "gross", label: "Bruto", num: true, render: (x) => <E v={x.gross} /> },
            { key: "withheld_es", label: "Ret. España", num: true, render: (x) => <E v={x.withheld_es} /> },
            { key: "withheld_foreign", label: "Ret. origen", num: true, render: (x) => <E v={x.withheld_foreign} /> },
            { key: "fee", label: "Gastos", num: true, render: (x) => <E v={x.fee} /> },
          ]} empty="Sin rendimientos en el ejercicio." />
        </Card>
      )}
    </Async>
  );
}

function ModelsTab({ q, year }: { q: Q; year: number }) {
  const m = useApi<Models>("/tax/models", q);
  const filings = useApi<Filing[]>("/tax/filings", { user_id: q.user_id });
  const [f, setF] = useState({ model: "720", category: "accounts", year: String(year), declared_value: "" });
  const [err, setErr] = useState<string | null>(null);
  const add = async () => {
    setErr(null);
    try {
      await api.post("/tax/filings", { ...f, year: Number(f.year), user_id: q.user_id });
      filings.reload();
      m.reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const block = (title: string, b: Models["720"]) => (
    <Card title={title} tools={b.must_file ? <Status level="serious">Obligación probable · plazo {b.deadline}</Status> : <Status level="good">Sin obligación aparente</Status>}>
      {b.rows.length ? b.rows.map((r) => (
        <div key={r.category} style={{ marginBottom: 12 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <b>{CAT_720[r.category] ?? r.category}</b>
            <span>{r.must_file ? <Status level="serious">Declarar</Status> : <Status level="good">No</Status>} <E v={r.total} /></span>
          </div>
          <div className="small muted">{r.reason}{r.last_declared !== null && <> · último declarado <E v={r.last_declared} /></>}</div>
          <ul className="small" style={{ margin: "4px 0 0 18px", padding: 0 }}>
            {Object.entries(r.detail).map(([k, v]) => <li key={k}>{k}: {typeof v === "number" ? <E v={v} /> : <>saldo 31/12 <E v={v.dec31} /> · media 4T <E v={v.q4_avg} /></>}</li>)}
          </ul>
        </div>
      )) : <Empty>Sin bienes en el extranjero.</Empty>}
    </Card>
  );
  return (
    <Async state={m}>
      {(d) => (
        <div className="stack" style={{ gap: 14 }}>
          <div className="grid cols-2">
            {block("Modelo 720 — bienes en el extranjero", d["720"])}
            {block("Modelo 721 — criptomonedas en el extranjero", d["721"])}
          </div>
          <Card title="Notas"><ul className="small" style={{ margin: 0, paddingLeft: 18 }}>{d.notes.map((n, i) => <li key={i}>{n}</li>)}</ul></Card>
          <Card title="Declaraciones presentadas (para calcular si hay que volver a declarar: +20 000 €)">
            <ErrorBox error={err} />
            <div className="form-grid">
              <Field label="Modelo"><Select value={f.model} onChange={(v) => setF({ ...f, model: v })} options={{ 720: "720", 721: "721" }} /></Field>
              <Field label="Categoría"><Select value={f.category} onChange={(v) => setF({ ...f, category: v })} options={CAT_720} /></Field>
              <Field label="Ejercicio"><input type="number" value={f.year} onChange={(e) => setF({ ...f, year: e.target.value })} /></Field>
              <Field label="Valor declarado €"><input type="number" step="0.01" value={f.declared_value} onChange={(e) => setF({ ...f, declared_value: e.target.value })} /></Field>
              <div className="field"><span>&nbsp;</span><button className="primary" onClick={add} disabled={!f.declared_value}>Registrar</button></div>
            </div>
            <Table rows={filings.data ?? []} rowKey={(r) => r.id} cols={[
              { key: "model", label: "Modelo" }, { key: "year", label: "Ejercicio" }, { key: "category", label: "Categoría", render: (r) => CAT_720[r.category] ?? r.category },
              { key: "declared_value", label: "Valor", num: true, render: (r) => <E v={r.declared_value} /> },
              { key: "x", label: "", render: (r) => <button className="small danger" onClick={async () => { await api.del(`/tax/filings/${r.id}`); filings.reload(); m.reload(); }}>✕</button> },
            ]} empty="No has registrado declaraciones anteriores." />
          </Card>
          <Disclaimer>{d.disclaimer}</Disclaimer>
        </div>
      )}
    </Async>
  );
}

function WealthTab({ q }: { q: Q }) {
  const w = useApi<Wealth>("/tax/wealth", q);
  return (
    <Async state={w}>
      {(d) => (
        <div className="grid cols-2">
          <Card title="Impuesto sobre el Patrimonio (modelo 714) e ISGF" tools={d.must_file_714 ? <Status level="serious">Obligación probable de presentar el 714</Status> : <Status level="good">Sin obligación aparente</Status>}>
            <KV items={[
              ["Bienes y derechos brutos", <E key="a" v={d.gross_assets} />], ["Exentos (vivienda habitual, hasta 300 000 €)", <E key="h" v={-d.habitual_home_exempt} />],
              ["Otros exentos (planes de pensiones…)", <E key="e" v={-d.exempt_assets} />], ["Deudas deducibles", <E key="d" v={-d.debts} />],
              [<b key="bi">Base imponible</b>, <b key="biv"><E v={d.base_imponible} /></b>], ["Mínimo exento", <E key="m" v={-d.exempt_minimum} />],
              ["Base liquidable", <E key="bl" v={d.base_liquidable} />], ["Cuota (escala estatal)", <E key="c" v={d.cuota_ip_state_scale} />],
              [`Bonificación autonómica ${d.bonus_pct} %`, <E key="b" v={d.cuota_ip_state_scale - d.cuota_ip} />], [<b key="ci">Cuota IP estimada</b>, <b key="civ"><E v={d.cuota_ip} /></b>],
              ["Impuesto de Solidaridad de Grandes Fortunas", <E key="s" v={d.cuota_solidaridad} />],
            ]} />
          </Card>
          <Card title="Criterios">
            <p className="small">{d.note}</p>
            <p className="small">{d.valuation_note}</p>
            <p className="small muted">El mínimo exento y la bonificación de tu comunidad se ajustan en «Perfil fiscal».</p>
            <Disclaimer>{d.disclaimer}</Disclaimer>
          </Card>
        </div>
      )}
    </Async>
  );
}

function Checklist({ q, year }: { q: Q; year: number }) {
  const c = useApi<{ year: number; items: ChecklistItem[]; done: number; total: number }>("/tax/checklist", q);
  const [upload, setUpload] = useState<ChecklistItem | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [err, setErr] = useState<string | null>(null);
  const save = async (it: ChecklistItem, done: boolean, n?: string) => {
    setErr(null);
    try {
      await api.put("/tax/checklist", { key: it.key, done, notes: n ?? it.notes, year: q.year, user_id: q.user_id });
      c.reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const openDoc = async (id: number) => {
    try { await download(`/documents/${id}/download`, { inline: 1 }, { open: true }); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <Async state={c}>
      {(d) => (
        <Card title={`Documentación para la Renta ${d.year}`} tools={<span className="small">{d.done}/{d.total} listo</span>}>
          <Progress value={d.done} max={d.total || 1} label="Progreso de la checklist" />
          <ErrorBox error={err} />
          <p className="small muted" style={{ marginTop: 8 }}>Generada a partir de tus cuentas, activos y operaciones del año. Al adjuntar un documento el punto se marca como hecho.</p>
          <ul className="list-plain">
            {d.items.map((it) => (
              <li key={it.key} style={{ alignItems: "flex-start" }}>
                <input type="checkbox" checked={it.done} onChange={(e) => save(it, e.target.checked)} aria-label={it.title} style={{ marginTop: 4 }} />
                <div style={{ flex: 1 }}>
                  <div><b>{it.title}</b> {it.done ? <Status level="good">hecho</Status> : <Status level="warning">pendiente</Status>}</div>
                  <div className="small muted">{it.help}</div>
                  {it.documents.length > 0 && <div className="small">📎 {it.documents.map((doc, i) => <span key={doc.id}>{i > 0 && ", "}<a href="#" onClick={(e) => { e.preventDefault(); void openDoc(doc.id); }}>{doc.title}</a></span>)}</div>}
                  <input className="small" style={{ marginTop: 4 }} placeholder="Notas" value={notes[it.key] ?? it.notes ?? ""} onChange={(e) => setNotes({ ...notes, [it.key]: e.target.value })} onBlur={() => notes[it.key] !== undefined && notes[it.key] !== (it.notes ?? "") && save(it, it.done, notes[it.key])} />
                </div>
                <button className="small" onClick={() => setUpload(it)}>⤒ Adjuntar</button>
              </li>
            ))}
          </ul>
          {upload && (
            <DocUpload
              defaults={{ checklist_key: upload.key, tax_year: year, title: upload.title, account_id: upload.account_id, asset_id: upload.asset_id, user_id: q.user_id ? Number(q.user_id) : undefined, category: upload.key.startsWith("aeat") ? "aeat" : upload.key.startsWith("renta") ? "declaration" : "tax_certificate" }}
              onClose={() => setUpload(null)}
              onSaved={() => { setUpload(null); c.reload(); }}
            />
          )}
        </Card>
      )}
    </Async>
  );
}

function Carryforwards({ q }: { q: Q }) {
  const c = useApi<Carry[]>("/tax/carryforwards", { user_id: q.user_id });
  const r = useReport(q);
  const [f, setF] = useState({ origin_year: String((q.year ?? new Date().getFullYear()) - 1), kind: "gp", amount: "", notes: "" });
  const [err, setErr] = useState<string | null>(null);
  const add = async () => {
    setErr(null);
    try {
      await api.post("/tax/carryforwards", { ...f, origin_year: Number(f.origin_year), user_id: q.user_id });
      setF({ ...f, amount: "", notes: "" });
      c.reload();
      r.reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <div className="grid cols-2">
      <Card title="Saldos negativos de años anteriores (introducidos a mano)" hint="De tu declaración anterior: «saldos negativos pendientes de compensar».">
        <ErrorBox error={err} />
        <div className="form-grid">
          <Field label="Año de origen"><input type="number" value={f.origin_year} onChange={(e) => setF({ ...f, origin_year: e.target.value })} /></Field>
          <Field label="Tipo"><Select value={f.kind} onChange={(v) => setF({ ...f, kind: v })} options={GP_CAT} /></Field>
          <Field label="Importe pendiente €"><input type="number" step="0.01" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
          <Field label="Notas"><input value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
        </div>
        <div className="row end" style={{ marginTop: 8 }}><button className="primary" onClick={add} disabled={!f.amount}>Añadir</button></div>
        <Table rows={c.data ?? []} rowKey={(x) => x.id} cols={[
          { key: "origin_year", label: "Origen" }, { key: "kind", label: "Tipo", render: (x) => GP_CAT[x.kind] },
          { key: "amount", label: "Importe", num: true, render: (x) => <E v={x.amount} /> }, { key: "notes", label: "Notas", render: (x) => x.notes ?? "" },
          { key: "d", label: "", render: (x) => <button className="small danger" onClick={async () => { await api.del(`/tax/carryforwards/${x.id}`); c.reload(); r.reload(); }}>✕</button> },
        ]} empty="Ninguno registrado." />
      </Card>
      <Card title="Arrastre calculado por la aplicación">
        {r.data ? (
          <>
            <KV items={(r.data.carryforwards_in ?? []).map((x) => [`${x.origin_year} · ${GP_CAT[x.kind] ?? x.kind}`, <E key={`${x.origin_year}${x.kind}`} v={x.amount} />])} />
            {!r.data.carryforwards_in?.length && <Empty>No hay saldos negativos que lleguen a este ejercicio.</Empty>}
            <p className="small muted">Se calcula encadenando los ejercicios con operaciones registradas; los saldos introducidos a mano se suman. Plazo: 4 años.</p>
          </>
        ) : <ErrorBox error={r.error} />}
      </Card>
    </div>
  );
}

function Profile({ q }: { q: Q }) {
  const p = useApi<{ year: number; data: Record<string, unknown> }>("/tax/profile", q);
  const [d, setD] = useState<Record<string, string | boolean>>({});
  const [saved, setSaved] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (p.data) setD(Object.fromEntries(Object.entries(p.data.data).map(([k, v]) => [k, typeof v === "boolean" ? v : String(v ?? "")])));
  }, [p.data]);
  const fld = (k: string, l: ReactNode, help?: string, type = "number") => (
    <Field label={l} help={help}><input type={type} step="any" value={String(d[k] ?? "")} onChange={(e) => setD({ ...d, [k]: e.target.value })} /></Field>
  );
  const save = async () => {
    setErr(null);
    setSaved(false);
    try {
      const data: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(d)) data[k] = typeof v === "boolean" ? v : v === "" ? null : ["notes", "region"].includes(k) ? v : Number(v);
      await api.put("/tax/profile", { data, year: q.year, user_id: q.user_id });
      setSaved(true);
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <Async state={p}>
      {(pp) => (
        <Card title={`Perfil fiscal ${pp.year}`} hint="Datos que no salen de tus cuentas y afinan las estimaciones.">
          <ErrorBox error={err} />
          {saved && <Notice kind="ok">Guardado.</Notice>}
          <div className="form-grid">
            {fld("marginal_rate_general", "Tipo marginal base general %", "Para estimar el ahorro por planes de pensiones.")}
            {fld("company_pension_contribution", "Aportación de la empresa al plan €", "Cuenta para el límite conjunto.")}
            {fld("work_income", "Rendimientos del trabajo íntegros €", "Registro (no se calcula la base general).")}
            {fld("work_withholdings", "Retenciones del trabajo €", "Registro.")}
            {fld("patrimonio_exempt_minimum", "Mínimo exento Patrimonio €", "Estatal 700 000 €; varía por CCAA.")}
            {fld("patrimonio_bonus_pct", "Bonificación autonómica Patrimonio %", "Madrid/Andalucía 100 %, etc.")}
            {fld("region", "Comunidad autónoma", undefined, "text")}
          </div>
          <div className="row" style={{ marginTop: 8 }}>
            <label className="inline-check"><input type="checkbox" checked={!!d.rent_contracts_new} onChange={(e) => setD({ ...d, rent_contracts_new: e.target.checked })} /> Contratos de alquiler de vivienda posteriores al 26/05/2023 (reducciones Ley 12/2023)</label>
            <label className="inline-check"><input type="checkbox" checked={!!d.joint_filing} onChange={(e) => setD({ ...d, joint_filing: e.target.checked })} /> Tributación conjunta (registro)</label>
          </div>
          <Field label="Notas"><textarea value={String(d.notes ?? "")} onChange={(e) => setD({ ...d, notes: e.target.value })} /></Field>
          <div className="row end" style={{ marginTop: 8 }}><button className="primary" onClick={save}>Guardar</button></div>
        </Card>
      )}
    </Async>
  );
}

function Tools({ q }: { q: Q }) {
  const h = useApi<Harvest>("/tax/harvest", { user_id: q.user_id });
  return (
    <Async state={h}>
      {(d) => (
        <div className="stack" style={{ gap: 14 }}>
          <div className="grid cols-3">
            <Stat label={`Ganancias realizadas ${d.year}`} value={<E v={d.realized_gains_ytd} />} />
            <Stat label={`Pérdidas realizadas ${d.year}`} value={<E v={d.realized_losses_ytd} />} />
            <Stat label={`RCM acumulado ${d.year}`} value={<E v={d.rcm_ytd} />} />
          </div>
          <Card title="Cosecha de pérdidas: posiciones con minusvalía latente">
            <Table rows={d.candidates} rowKey={(c) => c.asset_id} cols={[
              { key: "name", label: "Activo", render: (c) => <Link to={`/assets/${c.asset_id}`}>{c.name}</Link> },
              { key: "value", label: "Valor", num: true, render: (c) => <E v={c.value} /> },
              { key: "unrealized", label: "Pérdida latente", num: true, render: (c) => <E v={c.unrealized} colored /> },
              { key: "w", label: "Ventana antiaplicación", render: (c) => (c.wash_sale_window_months ? `${c.wash_sale_window_months} meses antes/después` : "Sin ventana configurada para este tipo") },
              { key: "f", label: "Alternativa", render: (c) => (c.fund_transfer_alternative ? "Traspaso entre fondos sin tributar" : "—") },
            ]} empty="No hay posiciones en pérdidas." />
            <p className="small" style={{ marginTop: 8 }}>{d.note}</p>
            <p className="small muted">Para simular la venta de un activo concreto (FIFO e impuesto) abre su ficha y pulsa «Simular venta».</p>
          </Card>
          <Disclaimer>{d.disclaimer}</Disclaimer>
        </div>
      )}
    </Async>
  );
}

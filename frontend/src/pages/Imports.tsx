import { useState } from "react";
import { api, download } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { usePrefs } from "../lib/prefs";
import { date } from "../lib/format";
import { label, TX_TYPES } from "../lib/labels";
import type { Account } from "../lib/types";
import { Async, Badge, Card, ErrorBox, Field, Notice, PageHeader, Select, Table, Tabs, Money } from "../components/ui";

interface Fmt { label: string; verified: boolean }
interface PreviewRow { date: string; type: string; amount: number; currency: string; quantity: number | null; price: number | null; fee: number; description: string | null; counterparty: string | null; external_id: string | null; asset: { symbol?: string; isin?: string; name?: string } | null; warnings: string[]; duplicate: boolean }
interface Preview { rows: PreviewRow[]; count: number; duplicates: number; new: number; warnings: string[]; format?: Fmt }
interface Batch { id: number; source: string; filename: string | null; account_id: number | null; row_count: number; created_count: number; skipped_count: number; status: string; created_at: string; undone_at: string | null }

const MAP_FIELDS: [string, string][] = [
  ["date", "Fecha *"], ["amount", "Importe (con signo)"], ["debit", "Cargo (columna aparte)"], ["credit", "Abono (columna aparte)"], ["description", "Descripción"],
  ["counterparty", "Contraparte"], ["type", "Tipo de operación"], ["quantity", "Cantidad"], ["price", "Precio"], ["fee", "Comisión"], ["currency", "Divisa"],
  ["symbol", "Símbolo"], ["isin", "ISIN"], ["name", "Nombre del valor"], ["external_id", "Identificador único"],
];

export default function Imports() {
  const t = useT();
  const [tab, setTab] = useState<"file" | "history" | "backup">("file");
  return (
    <>
      <PageHeader title={t("Importar")} sub="Extractos bancarios (Norma 43), CSV/Excel de cualquier banco o bróker, copias de seguridad y migración de la v1." />
      <Tabs value={tab} onChange={setTab} tabs={[["file", "Importar archivo"], ["history", "Historial"], ["backup", "Copia de seguridad y migración"]]} />
      {tab === "file" && <ImportFile />}
      {tab === "history" && <History />}
      {tab === "backup" && <Backup />}
    </>
  );
}

function ImportFile() {
  const { locale } = usePrefs();
  const formats = useApi<Record<string, Fmt>>("/imports/formats");
  const accounts = useApi<Account[]>("/accounts", { values: 0 });
  const [fmt, setFmt] = useState("generic");
  const [acc, setAcc] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [cols, setCols] = useState<{ columns: string[]; sample: Record<string, string>[]; rows: number } | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [opts, setOpts] = useState({ date_format: "", sign: "signed", default_type: "" });
  const [prev, setPrev] = useState<Preview | null>(null);
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [skipDup, setSkipDup] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState<Batch | null>(null);

  const fullMapping = () => JSON.stringify({ ...Object.fromEntries(Object.entries(mapping).filter(([, v]) => v)), ...Object.fromEntries(Object.entries(opts).filter(([, v]) => v)) });
  const wrap = async (fn: () => Promise<void>) => {
    setBusy(true);
    setErr(null);
    try { await fn(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const loadCols = (f: File) => wrap(async () => {
    const c = await api.upload<{ columns: string[]; sample: Record<string, string>[]; rows: number }>("/imports/columns", { file: f });
    setCols(c);
    const guess: Record<string, string> = {};
    const find = (...words: string[]) => c.columns.find((col) => words.some((w) => col.toLowerCase().includes(w)));
    guess.date = find("fecha", "date") ?? "";
    guess.amount = find("importe", "amount", "cantidad") ?? "";
    guess.description = find("concepto", "descrip", "description") ?? "";
    setMapping(guess);
  });
  const preview = () => wrap(async () => {
    if (!file || !acc) throw new Error("Elige cuenta y archivo");
    const p = await api.upload<Preview>("/imports/preview", { file, account_id: acc, format: fmt, mapping: fmt === "generic" ? fullMapping() : undefined });
    setPrev(p);
    setSel(new Set(p.rows.map((r, i) => (r.duplicate ? -1 : i)).filter((i) => i >= 0)));
  });
  const apply = () => wrap(async () => {
    if (!file || !acc) return;
    const b = await api.upload<Batch>("/imports/apply", { file, account_id: acc, format: fmt, mapping: fmt === "generic" ? fullMapping() : undefined, selected: JSON.stringify([...sel]), skip_duplicates: skipDup ? "1" : "0" });
    setDone(b);
    setPrev(null);
  });

  const f = formats.data?.[fmt];
  return (
    <div className="stack" style={{ gap: 14 }}>
      <Card title="1. Origen">
        <div className="form-grid">
          <Field label="Formato"><Select value={fmt} onChange={(v) => { setFmt(v); setPrev(null); }} options={Object.entries(formats.data ?? {}).map(([k, v]) => [k, v.label] as [string, string])} /></Field>
          <Field label="Cuenta destino"><Select value={acc} onChange={setAcc} options={(accounts.data ?? []).map((a) => [a.id, a.name] as [number, string])} empty="— Elige —" /></Field>
          <Field label="Archivo"><input type="file" accept=".csv,.txt,.xlsx,.xls,.n43,.q43,.aeb" onChange={(e) => { const x = e.target.files?.[0] ?? null; setFile(x); setPrev(null); setDone(null); if (x && fmt === "generic") void loadCols(x); }} /></Field>
        </div>
        {f && !f.verified && <Notice>Formato en beta: el parser se ha escrito con la documentación pública del formato, no con extractos reales. Revisa la vista previa con atención.</Notice>}
      </Card>
      <ErrorBox error={err} />
      {done && <Notice kind="ok">Importación aplicada: {done.created_count} movimientos creados, {done.skipped_count} omitidos. Puedes deshacerla desde «Historial».</Notice>}

      {fmt === "generic" && cols && (
        <Card title="2. Columnas" hint={`${cols.rows} filas · ${cols.columns.length} columnas`}>
          <div className="form-grid">
            {MAP_FIELDS.map(([k, l]) => (
              <Field key={k} label={l}><Select value={mapping[k] ?? ""} onChange={(v) => setMapping({ ...mapping, [k]: v })} options={cols.columns.map((c) => [c, c] as [string, string])} empty="—" /></Field>
            ))}
            <Field label="Formato de fecha" help="Vacío = detectar. Ej.: %d/%m/%Y"><input value={opts.date_format} onChange={(e) => setOpts({ ...opts, date_format: e.target.value })} /></Field>
            <Field label="Signo del importe"><Select value={opts.sign} onChange={(v) => setOpts({ ...opts, sign: v })} options={{ signed: "Positivo = entrada, negativo = salida", positive_is_expense: "Positivo = gasto" }} /></Field>
            <Field label="Tipo por defecto" help="Para brókers sin columna de tipo."><Select value={opts.default_type} onChange={(v) => setOpts({ ...opts, default_type: v })} options={TX_TYPES} empty="Ingreso/gasto según signo" /></Field>
          </div>
          <details style={{ marginTop: 10 }}><summary className="small">Ver primeras filas</summary>
            <div className="table-wrap"><table><thead><tr>{cols.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead><tbody>{cols.sample.map((r, i) => <tr key={i}>{cols.columns.map((c) => <td key={c} className="small">{String(r[c] ?? "")}</td>)}</tr>)}</tbody></table></div>
          </details>
        </Card>
      )}

      <div className="row"><button className="primary" onClick={preview} disabled={busy || !file || !acc}>{busy ? "Procesando…" : "Vista previa"}</button></div>

      {prev && (
        <Card title="3. Vista previa" hint={`${prev.count} filas · ${prev.new} nuevas · ${prev.duplicates} ya importadas`} tools={<>
          <label className="inline-check small"><input type="checkbox" checked={skipDup} onChange={(e) => setSkipDup(e.target.checked)} /> Omitir duplicados</label>
          <button className="primary" onClick={apply} disabled={busy || sel.size === 0}>Importar {sel.size} filas</button>
        </>}>
          {prev.warnings.map((w, i) => <Notice key={i}>{w}</Notice>)}
          <div className="table-wrap" style={{ maxHeight: 520, overflowY: "auto" }}>
            <table>
              <thead><tr><th><input type="checkbox" aria-label="Todas" checked={sel.size === prev.rows.length} onChange={(e) => setSel(e.target.checked ? new Set(prev.rows.map((_, i) => i)) : new Set())} /></th><th>Fecha</th><th>Tipo</th><th>Descripción</th><th>Valor</th><th className="num">Importe</th><th /></tr></thead>
              <tbody>
                {prev.rows.map((r, i) => (
                  <tr key={i} style={r.duplicate ? { opacity: 0.55 } : undefined}>
                    <td><input type="checkbox" aria-label="Fila" checked={sel.has(i)} onChange={() => setSel((s) => { const n = new Set(s); if (n.has(i)) n.delete(i); else n.add(i); return n; })} /></td>
                    <td className="nowrap">{date(r.date, locale)}</td>
                    <td>{label(TX_TYPES, r.type)}</td>
                    <td>{r.description}<div className="small muted">{r.counterparty}</div></td>
                    <td className="small">{r.asset ? `${r.asset.name ?? ""} ${r.asset.symbol ?? r.asset.isin ?? ""}` : ""}{r.quantity !== null && ` · ${r.quantity} × ${r.price ?? "—"}`}</td>
                    <td className="num"><Money v={r.amount} ccy={r.currency} /></td>
                    <td>{r.duplicate && <Badge>duplicado</Badge>} {r.warnings.map((w, j) => <Badge key={j} title={w}>⚠</Badge>)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}

function History() {
  const { locale } = usePrefs();
  const b = useApi<Batch[]>("/imports/batches");
  const accounts = useApi<Account[]>("/accounts", { values: 0 });
  const [err, setErr] = useState<string | null>(null);
  const name = new Map((accounts.data ?? []).map((a) => [a.id, a.name]));
  return (
    <Card title="Importaciones">
      <ErrorBox error={err} />
      <Async state={b}>
        {(rows) => (
          <Table rows={rows} rowKey={(r) => r.id} cols={[
            { key: "created_at", label: "Fecha", render: (r) => date(r.created_at, locale) },
            { key: "source", label: "Formato" },
            { key: "filename", label: "Archivo", render: (r) => r.filename ?? "—" },
            { key: "account_id", label: "Cuenta", render: (r) => (r.account_id ? name.get(r.account_id) : "—") },
            { key: "created_count", label: "Creados", num: true },
            { key: "skipped_count", label: "Omitidos", num: true },
            { key: "status", label: "Estado", render: (r) => (r.status === "undone" ? <Badge>deshecha {date(r.undone_at, locale)}</Badge> : "aplicada") },
            { key: "x", label: "", render: (r) => r.status !== "undone" && <button className="small danger" onClick={async () => {
              if (!window.confirm("¿Deshacer la importación? Se eliminarán sus movimientos.")) return;
              try { await api.post(`/imports/batches/${r.id}/undo`); b.reload(); } catch (e) { setErr((e as Error).message); }
            }}>Deshacer</button> },
          ]} empty="Sin importaciones." />
        )}
      </Async>
    </Card>
  );
}

function Backup() {
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<string>) => {
    setErr(null); setMsg(null); setBusy(true);
    try { setMsg(await fn()); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="grid cols-3">
      <Card title="Exportar copia completa">
        <p className="small">JSON con todas las cuentas, activos, movimientos, valoraciones, objetivos y configuración del hogar. No incluye los IBAN ni el contenido de los documentos (copia aparte la carpeta de datos del servidor). Aun así contiene tu información financiera: guárdalo en un lugar seguro.</p>
        <button className="primary" disabled={busy} onClick={() => run(async () => { await download("/imports/backup"); return "Copia descargada."; })}>⤓ Descargar copia</button>
      </Card>
      <Card title="Restaurar copia">
        <p className="small">Solo en un hogar vacío. Los miembros se emparejan por correo electrónico.</p>
        <input type="file" accept=".json" disabled={busy} onChange={(e) => { const f = e.target.files?.[0]; if (f) void run(async () => { const c = await api.upload<Record<string, number>>("/imports/restore", { file: f }); return `Restaurado: ${Object.entries(c).map(([k, v]) => `${v} ${k}`).join(", ")}`; }); }} />
      </Card>
      <Card title="Migrar desde InvestDashboard v1">
        <p className="small">Importa la tabla de activos de la v1 como una cuenta de bróker. Sube el archivo <code>.db</code> antiguo o deja vacío para usar el configurado en el servidor.</p>
        <div className="row">
          <input type="file" accept=".db,.sqlite,.sqlite3" disabled={busy} onChange={(e) => { const f = e.target.files?.[0]; if (f) void run(async () => { const r = await api.upload<{ assets: number; needs_review: number }>("/imports/migrate-v1", { file: f }); return `Migrados ${r.assets} activos (${r.needs_review} para revisar).`; }); }} />
          <button disabled={busy} onClick={() => run(async () => { const r = await api.post<{ assets: number; needs_review: number }>("/imports/migrate-v1"); return `Migrados ${r.assets} activos (${r.needs_review} para revisar).`; })}>Usar la del servidor</button>
        </div>
      </Card>
      {(err || msg) && <div className="span-all">{err ? <ErrorBox error={err} /> : <Notice kind="ok">{msg}</Notice>}</div>}
    </div>
  );
}

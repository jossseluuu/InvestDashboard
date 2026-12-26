import { useState } from "react";
import { api, download } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { usePrefs } from "../lib/prefs";
import { date } from "../lib/format";
import { DOC_CATEGORIES, label } from "../lib/labels";
import type { Account, DocumentRow } from "../lib/types";
import { DocUpload } from "../components/forms";
import { Async, Card, ErrorBox, Field, Modal, PageHeader, Select, Table } from "../components/ui";

function size(n: number) {
  return n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} kB`;
}

export default function Documents() {
  const t = useT();
  const { locale } = usePrefs();
  const [year, setYear] = useState("");
  const [cat, setCat] = useState("");
  const docs = useApi<DocumentRow[]>("/documents", { tax_year: year || undefined, category: cat || undefined });
  const accounts = useApi<Account[]>("/accounts", { values: 0 });
  const [upload, setUpload] = useState(false);
  const [edit, setEdit] = useState<DocumentRow | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const accName = new Map((accounts.data ?? []).map((a) => [a.id, a.name]));
  const thisYear = new Date().getFullYear();

  const act = async (fn: () => Promise<unknown>) => {
    setErr(null);
    try { await fn(); docs.reload(); } catch (e) { setErr((e as Error).message); }
  };

  return (
    <>
      <PageHeader title={t("Documentos")} sub="Certificados fiscales, extractos, contratos, escrituras y justificantes. Guardados cifrados en tu servidor." actions={<button className="primary" onClick={() => setUpload(true)}>⤒ Subir documento</button>} />
      <Card>
        <div className="form-grid">
          <Field label="Ejercicio"><Select value={year} onChange={setYear} options={Array.from({ length: 10 }, (_, i) => String(thisYear - i)).map((y) => [y, y] as [string, string])} empty="Todos" /></Field>
          <Field label={t("Categoría")}><Select value={cat} onChange={setCat} options={DOC_CATEGORIES} empty="Todas" /></Field>
        </div>
      </Card>
      <div style={{ height: 14 }} />
      <ErrorBox error={err} />
      <Card>
        <Async state={docs}>
          {(rows) => (
            <Table rows={rows} rowKey={(d) => d.id} cols={[
              { key: "title", label: "Título", sort: (d) => d.title, render: (d) => <>{d.title}<div className="small muted">{d.filename} · {size(d.size)}</div></> },
              { key: "category", label: t("Categoría"), render: (d) => label(DOC_CATEGORIES, d.category) },
              { key: "tax_year", label: "Ejercicio", sort: (d) => d.tax_year ?? 0, render: (d) => d.tax_year ?? "—" },
              { key: "account_id", label: t("Cuenta"), render: (d) => (d.account_id ? accName.get(d.account_id) : "—") },
              { key: "created_at", label: "Subido", sort: (d) => d.created_at, render: (d) => date(d.created_at, locale) },
              { key: "x", label: "", render: (d) => <span className="row">
                <button className="small" onClick={() => act(() => download(`/documents/${d.id}/download`, { inline: 1 }, { open: true }))}>Abrir</button>
                <button className="small" onClick={() => act(() => download(`/documents/${d.id}/download`))}>⤓</button>
                <button className="small" onClick={() => setEdit(d)}>{t("Editar")}</button>
                <button className="small danger" onClick={() => window.confirm(`¿Eliminar «${d.title}»?`) && act(() => api.del(`/documents/${d.id}`))}>✕</button>
              </span> },
            ]} initialSort={{ key: "created_at", desc: true }} empty="Sin documentos. Sube los certificados fiscales de tus entidades para tenerlo todo a mano en la campaña de la Renta." />
          )}
        </Async>
      </Card>
      {upload && <DocUpload onClose={() => setUpload(false)} onSaved={() => { setUpload(false); docs.reload(); }} />}
      {edit && <EditDoc doc={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); docs.reload(); }} />}
    </>
  );
}

function EditDoc({ doc, onClose, onSaved }: { doc: DocumentRow; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ title: doc.title, category: doc.category ?? "other", tax_year: doc.tax_year ? String(doc.tax_year) : "", notes: doc.notes ?? "" });
  const [err, setErr] = useState<string | null>(null);
  const save = async () => {
    try { await api.put(`/documents/${doc.id}`, { ...f, tax_year: f.tax_year || null }); onSaved(); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <Modal title="Editar documento" onClose={onClose} footer={<><button onClick={onClose}>Cancelar</button><button className="primary" onClick={save}>Guardar</button></>}>
      <ErrorBox error={err} />
      <div className="form-grid">
        <Field label="Título"><input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Categoría"><Select value={f.category} onChange={(v) => setF({ ...f, category: v })} options={DOC_CATEGORIES} /></Field>
        <Field label="Ejercicio"><input type="number" value={f.tax_year} onChange={(e) => setF({ ...f, tax_year: e.target.value })} /></Field>
      </div>
      <Field label="Notas"><input value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
    </Modal>
  );
}

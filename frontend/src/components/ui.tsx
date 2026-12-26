// Shared UI primitives. Amounts always go through <Money>/<Pct> so privacy mode can blur them.
import { ReactNode, useEffect, useMemo, useState } from "react";
import { money, Num, pct, sign, toNum } from "../lib/format";
import { usePrefs } from "../lib/prefs";
import { useT } from "../lib/i18n";

let baseCurrency = "EUR";
export function setBaseCurrency(c: string) {
  baseCurrency = c;
}
export function useBase() {
  const { currency } = usePrefs();
  return currency || baseCurrency;
}

export function Money({ v, ccy, compact, colored, decimals }: { v: Num; ccy?: string; compact?: boolean; colored?: boolean; decimals?: number }) {
  const { locale } = usePrefs();
  const base = useBase();
  const cls = colored ? ` ${sign(v)}` : "";
  return <span className={`money num${cls}`}>{money(v, ccy || base, locale, { compact, decimals })}</span>;
}

export function Pct({ v, signed, colored, decimals }: { v: Num; signed?: boolean; colored?: boolean; decimals?: number }) {
  const { locale } = usePrefs();
  return <span className={`num${colored ? ` ${sign(v)}` : ""}`}>{pct(v, locale, { sign: signed, decimals })}</span>;
}

export function Card({ title, tools, hint, children, className = "" }: { title?: ReactNode; tools?: ReactNode; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {(title || tools) && (
        <div className="card-head">
          {title && <h2>{title}</h2>}
          {hint && <span className="hint">{hint}</span>}
          {tools && <div className="tools">{tools}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, delta, big }: { label: ReactNode; value: ReactNode; delta?: ReactNode; big?: boolean }) {
  return (
    <div className="card stat">
      <div className="label">{label}</div>
      <div className={`value${big ? " big" : ""}`}>{value}</div>
      {delta && <div className="delta">{delta}</div>}
    </div>
  );
}

export function PageHeader({ title, sub, actions }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-header">
      <div>
        <h1>{title}</h1>
        {sub && <div className="sub">{sub}</div>}
      </div>
      {actions && <div className="actions">{actions}</div>}
    </div>
  );
}

export function Spinner() {
  return <span className="spinner" role="status" aria-label="Cargando" />;
}

export function Loading() {
  const t = useT();
  return (
    <div className="loading-block">
      <Spinner /> {t("Cargando…")}
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: string | null | undefined; onRetry?: () => void }) {
  if (!error) return null;
  return (
    <div className="alert-box error" role="alert">
      ⚠ {error} {onRetry && <button className="small" onClick={onRetry}>Reintentar</button>}
    </div>
  );
}

export function Notice({ kind = "warn", children }: { kind?: "warn" | "info" | "ok" | "error"; children: ReactNode }) {
  const icon = { warn: "⚠", info: "ℹ", ok: "✔", error: "⛔" }[kind];
  return <div className={`alert-box ${kind === "warn" ? "" : kind}`}>{icon} {children}</div>;
}

export function Disclaimer({ children }: { children: ReactNode }) {
  return <p className="disclaimer">ℹ {children}</p>;
}

export function Empty({ children }: { children?: ReactNode }) {
  const t = useT();
  return <div className="empty">{children ?? t("Sin datos")}</div>;
}

/** Data-or-loading/error wrapper. */
export function Async<T>({ state, children }: { state: { data: T | undefined; error: string | null; loading: boolean; reload: () => void }; children: (d: T) => ReactNode }) {
  if (state.error) return <ErrorBox error={state.error} onRetry={state.reload} />;
  if (state.data === undefined) return <Loading />;
  return <>{children(state.data)}</>;
}

export type StatusLevel = "good" | "warning" | "serious" | "critical";
const STATUS_ICON: Record<StatusLevel, string> = { good: "✔", warning: "!", serious: "!!", critical: "✖" };
export function Status({ level, children }: { level: StatusLevel; children: ReactNode }) {
  return (
    <span className={`status ${level}`}>
      <span className="dot" aria-hidden />
      <span aria-hidden>{STATUS_ICON[level]}</span> {children}
    </span>
  );
}

export function Badge({ children, title }: { children: ReactNode; title?: string }) {
  return <span className="badge" title={title}>{children}</span>;
}

export function Modal({ title, onClose, children, footer, wide }: { title: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const fn = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", fn);
    return () => window.removeEventListener("keydown", fn);
  }, [onClose]);
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal${wide ? " wide" : ""}`} role="dialog" aria-modal="true">
        <header>
          <h2>{title}</h2>
          <button className="ghost icon" onClick={onClose} aria-label="Cerrar">✕</button>
        </header>
        <div className="body">{children}</div>
        {footer && <footer>{footer}</footer>}
      </div>
    </div>
  );
}

export function Field({ label, help, children, className }: { label: ReactNode; help?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={`field ${className || ""}`}>
      <span>{label}</span>
      {children}
      {help && <small className="help">{help}</small>}
    </label>
  );
}

type SelectProps = {
  value: string | number | undefined | null;
  onChange: (v: string) => void;
  options: [string | number, string][] | Record<string, string>;
  empty?: string;
} & Omit<React.SelectHTMLAttributes<HTMLSelectElement>, "value" | "onChange">;

export function Select({ value, onChange, options, empty, ...rest }: SelectProps) {
  const opts = Array.isArray(options) ? options : Object.entries(options);
  return (
    <select value={value ?? ""} onChange={(e) => onChange(e.target.value)} {...rest}>
      {empty !== undefined && <option value="">{empty}</option>}
      {opts.map(([k, v]) => (
        <option key={k} value={k}>{v}</option>
      ))}
    </select>
  );
}

export function Tabs<K extends string>({ tabs, value, onChange }: { tabs: [K, ReactNode][]; value: K; onChange: (k: K) => void }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map(([k, l]) => (
        <button key={k} role="tab" aria-selected={k === value} className={k === value ? "on" : ""} onClick={() => onChange(k)}>
          {l}
        </button>
      ))}
    </div>
  );
}

export function Seg<K extends string>({ options, value, onChange }: { options: [K, ReactNode][]; value: K; onChange: (k: K) => void }) {
  return (
    <div className="seg">
      {options.map(([k, l]) => (
        <button key={k} className={k === value ? "on" : ""} aria-pressed={k === value} onClick={() => onChange(k)}>{l}</button>
      ))}
    </div>
  );
}

export interface Col<R> {
  key: string;
  label: ReactNode;
  render?: (r: R) => ReactNode;
  num?: boolean;
  sort?: (r: R) => number | string | null;
  footer?: ReactNode;
}

/** Simple sortable table. */
export function Table<R>({ rows, cols, rowKey, empty, onRow, initialSort }: { rows: R[]; cols: Col<R>[]; rowKey: (r: R, i: number) => string | number; empty?: ReactNode; onRow?: (r: R) => void; initialSort?: { key: string; desc?: boolean } }) {
  const [sortBy, setSortBy] = useState(initialSort);
  const sorted = useMemo(() => {
    if (!sortBy) return rows;
    const c = cols.find((x) => x.key === sortBy.key);
    if (!c?.sort) return rows;
    const f = c.sort;
    return [...rows].sort((a, b) => {
      const va = f(a), vb = f(b);
      if (va === vb) return 0;
      if (va === null) return 1;
      if (vb === null) return -1;
      const r = va < vb ? -1 : 1;
      return sortBy.desc ? -r : r;
    });
  }, [rows, cols, sortBy]);
  if (!rows.length) return <Empty>{empty}</Empty>;
  const hasFooter = cols.some((c) => c.footer !== undefined);
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {cols.map((c) => (
              <th
                key={c.key}
                className={`${c.num ? "num" : ""} ${c.sort ? "sortable" : ""}`}
                onClick={c.sort ? () => setSortBy((s) => ({ key: c.key, desc: s?.key === c.key ? !s.desc : true })) : undefined}
                aria-sort={sortBy?.key === c.key ? (sortBy.desc ? "descending" : "ascending") : undefined}
              >
                {c.label}
                {sortBy?.key === c.key ? (sortBy.desc ? " ↓" : " ↑") : ""}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r, i) => (
            <tr key={rowKey(r, i)} onClick={onRow ? () => onRow(r) : undefined} style={onRow ? { cursor: "pointer" } : undefined}>
              {cols.map((c) => (
                <td key={c.key} className={c.num ? "num" : ""}>
                  {c.render ? c.render(r) : String((r as Record<string, unknown>)[c.key] ?? "—")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        {hasFooter && (
          <tfoot>
            <tr>
              {cols.map((c) => (
                <td key={c.key} className={c.num ? "num" : ""}>{c.footer}</td>
              ))}
            </tr>
          </tfoot>
        )}
      </table>
    </div>
  );
}

export function Progress({ value, max = 100, label }: { value: Num; max?: number; label?: string }) {
  const v = toNum(value) ?? 0;
  const p = Math.max(0, Math.min(100, (v / (max || 1)) * 100));
  return (
    <div className={`progress${v > max ? " over" : ""}`} role="progressbar" aria-valuenow={Math.round(p)} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
      <div style={{ width: `${p}%` }} />
    </div>
  );
}

export function KV({ items }: { items: [ReactNode, ReactNode][] }) {
  return (
    <dl className="kv">
      {items.map(([k, v], i) => (
        <div key={i} style={{ display: "contents" }}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

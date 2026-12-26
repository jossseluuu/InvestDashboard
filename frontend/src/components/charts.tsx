// Charts. Colours come from CSS tokens (light/dark selected separately in styles.css).
// Rules: one axis, no donuts, categorical hues in fixed order, text in text inks, 2px lines,
// legends for 2+ series, hover tooltips, table view available, privacy mode hides values.
import { ReactNode, useMemo, useState } from "react";
import {
  BarElement, CategoryScale, Chart as ChartJS, ChartOptions, Filler, LinearScale, LineElement, PointElement, Tooltip,
} from "chart.js";
import { Bar, Line } from "react-chartjs-2";
import { usePrefs } from "../lib/prefs";
import { money, monthLabel, date as fdate, pct } from "../lib/format";
import { useBase } from "./ui";

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, BarElement, Filler, Tooltip);

const HIDDEN = "•••";

export interface Tokens {
  ink: string; ink2: string; grid: string; axis: string; surface: string; accent: string;
  cat: string[]; seq: string[]; divNeg: string; divMid: string; divPos: string;
}

function readTokens(): Tokens {
  const s = getComputedStyle(document.documentElement);
  const v = (n: string) => s.getPropertyValue(n).trim() || "#888";
  return {
    ink: v("--ink"), ink2: v("--ink-2"), grid: v("--grid"), axis: v("--axis"), surface: v("--surface"), accent: v("--accent"),
    cat: [1, 2, 3, 4, 5, 6, 7, 8].map((i) => v(`--c${i}`)),
    seq: [100, 200, 300, 400, 500, 600, 700].map((i) => v(`--seq-${i}`)),
    divNeg: v("--div-neg"), divMid: v("--div-mid"), divPos: v("--div-pos"),
  };
}

export function useTokens(): Tokens {
  const { resolvedTheme } = usePrefs();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  return useMemo(readTokens, [resolvedTheme]);
}

/** Hex → rgba with alpha. */
export function alpha(hex: string, a: number) {
  const h = hex.replace("#", "");
  if (h.length !== 6) return hex;
  const n = parseInt(h, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
}

function mix(a: string, b: string, t: number) {
  const pa = parseInt(a.replace("#", ""), 16), pb = parseInt(b.replace("#", ""), 16);
  const ch = (p: number, s: number) => (p >> s) & 255;
  const c = (s: number) => Math.round(ch(pa, s) + (ch(pb, s) - ch(pa, s)) * t);
  return `#${((c(16) << 16) | (c(8) << 8) | c(0)).toString(16).padStart(6, "0")}`;
}

/** Diverging colour for a value in [-max, max]; grey midpoint. */
export function diverging(t: Tokens, v: number, max: number) {
  if (!Number.isFinite(v) || max <= 0) return t.divMid;
  const k = Math.max(-1, Math.min(1, v / max));
  return k >= 0 ? mix(t.divMid, t.divPos, k) : mix(t.divMid, t.divNeg, -k);
}

function useFormatters() {
  const { locale, privacy } = usePrefs();
  const base = useBase();
  return {
    privacy,
    m: (v: number, compact = false) => (privacy ? HIDDEN : money(v, base, locale, { compact })),
    p: (v: number) => pct(v, locale, { sign: true }),
    locale,
  };
}

function baseOptions(t: Tokens, opts: { yFmt: (v: number) => string; xMax?: number; stacked?: boolean; beginAtZero?: boolean }): ChartOptions<"line" | "bar"> {
  return {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    interaction: { mode: "index", intersect: false },
    plugins: {
      legend: { display: false },
      tooltip: {
        backgroundColor: t.surface, titleColor: t.ink, bodyColor: t.ink, borderColor: t.axis, borderWidth: 1,
        padding: 10, boxPadding: 4, usePointStyle: true,
      },
    },
    scales: {
      x: {
        stacked: opts.stacked,
        grid: { display: false },
        border: { color: t.axis },
        ticks: { color: t.ink2, maxTicksLimit: opts.xMax ?? 8, maxRotation: 0, autoSkip: true },
      },
      y: {
        stacked: opts.stacked,
        beginAtZero: opts.beginAtZero,
        grid: { color: t.grid },
        border: { display: false },
        ticks: { color: t.ink2, maxTicksLimit: 6, callback: (v) => opts.yFmt(Number(v)) },
      },
    },
  };
}

// ── frame: legend + chart/table toggle ──────────────────────────────────────

export interface LegendItem { label: string; color: string; kind?: "box" | "line" | "dash" }
export function Legend({ items }: { items: LegendItem[] }) {
  if (items.length < 2) return null;
  return (
    <div className="legend">
      {items.map((i) => (
        <span className="key" key={i.label}>
          <span className={`sw ${i.kind === "line" ? "line" : i.kind === "dash" ? "dash" : ""}`} style={{ background: i.color, borderColor: i.color }} />
          {i.label}
        </span>
      ))}
    </div>
  );
}

export function ChartFrame({ chart, table, legend, height = 260, ariaLabel }: { chart: ReactNode; table: ReactNode; legend?: LegendItem[]; height?: number; ariaLabel: string }) {
  const [asTable, setAsTable] = useState(false);
  return (
    <div>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 4 }}>
        {legend ? <Legend items={legend} /> : <span />}
        <button className="small ghost" onClick={() => setAsTable((x) => !x)} aria-pressed={asTable}>
          {asTable ? "📈 Ver gráfico" : "▦ Ver tabla"}
        </button>
      </div>
      {asTable ? (
        <div className="table-wrap" style={{ maxHeight: height + 60, overflowY: "auto" }}>{table}</div>
      ) : (
        <div className="chart-box" style={{ height }} role="img" aria-label={ariaLabel}>{chart}</div>
      )}
    </div>
  );
}

function SimpleTable({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <table>
      <thead><tr>{head.map((h, i) => <th key={h} className={i ? "num" : ""}>{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={j ? "num money" : ""}>{c}</td>)}</tr>)}</tbody>
    </table>
  );
}

// ── net worth: single-series area ───────────────────────────────────────────

export function AreaChart({ points, label = "Patrimonio neto", height = 260 }: { points: { date: string; value: number }[]; label?: string; height?: number }) {
  const t = useTokens();
  const f = useFormatters();
  const labels = points.map((p) => fdate(p.date, f.locale));
  const options = baseOptions(t, { yFmt: (v) => (f.privacy ? "" : f.m(v, true)) }) as ChartOptions<"line">;
  options.plugins!.tooltip!.callbacks = { label: (c) => ` ${label}: ${f.m(Number(c.parsed.y))}` };
  const data = {
    labels,
    datasets: [{
      label, data: points.map((p) => p.value), borderColor: t.accent, backgroundColor: alpha(t.accent, 0.12),
      fill: "origin" as const, borderWidth: 2, pointRadius: 0, pointHoverRadius: 4, pointHoverBorderColor: t.surface,
      pointHoverBorderWidth: 2, tension: 0.15,
    }],
  };
  return (
    <ChartFrame
      height={height}
      ariaLabel={`${label}: ${points.length} puntos`}
      chart={<Line data={data} options={options} />}
      table={<SimpleTable head={["Fecha", label]} rows={points.slice().reverse().map((p) => [fdate(p.date, f.locale), f.m(p.value)])} />}
    />
  );
}

// ── indexed lines (TWR vs benchmark), base 100 ──────────────────────────────

export function IndexedLines({ series, height = 260 }: { series: { name: string; points: { date: string; value: number }[]; dashed?: boolean }[]; height?: number }) {
  const t = useTokens();
  const f = useFormatters();
  const dates = Array.from(new Set(series.flatMap((s) => s.points.map((p) => p.date)))).sort();
  const maps = series.map((s) => new Map(s.points.map((p) => [p.date, p.value])));
  const colors = series.map((_, i) => (i === 0 ? t.cat[0] : t.ink2));
  const options = baseOptions(t, { yFmt: (v) => v.toFixed(0) }) as ChartOptions<"line">;
  options.plugins!.tooltip!.callbacks = { label: (c) => ` ${c.dataset.label}: ${Number(c.parsed.y).toFixed(1)} (${f.p(Number(c.parsed.y) - 100)})` };
  const data = {
    labels: dates.map((d) => fdate(d, f.locale)),
    datasets: series.map((s, i) => ({
      label: s.name, data: dates.map((d) => maps[i].get(d) ?? null), borderColor: colors[i], backgroundColor: colors[i],
      borderWidth: 2, borderDash: s.dashed ? [5, 4] : undefined, pointRadius: 0, pointHoverRadius: 4, spanGaps: true, tension: 0.1,
    })),
  };
  return (
    <ChartFrame
      height={height}
      ariaLabel="Rentabilidad indexada a 100"
      legend={series.map((s, i) => ({ label: s.name, color: colors[i], kind: s.dashed ? "dash" : "line" }))}
      chart={<Line data={data} options={options} />}
      table={<SimpleTable head={["Fecha", ...series.map((s) => s.name)]} rows={dates.slice().reverse().map((d) => [fdate(d, f.locale), ...maps.map((m) => (m.get(d) ?? NaN).toFixed(2))])} />}
    />
  );
}

// ── ranked horizontal bars (allocation by one dimension) ─────────────────────

export function RankedBars({ items, max = 10, labeler = (k: string) => k }: { items: Record<string, number> | { label: string; value: number }[]; max?: number; labeler?: (k: string) => string }) {
  const t = useTokens();
  const f = useFormatters();
  const rows = (Array.isArray(items) ? items : Object.entries(items).map(([label, value]) => ({ label, value })))
    .filter((r) => Math.abs(r.value) > 0.005)
    .sort((a, b) => b.value - a.value);
  const shown = rows.slice(0, max);
  const rest = rows.slice(max).reduce((s, r) => s + r.value, 0);
  if (rest > 0) shown.push({ label: "Otros", value: rest });
  const total = rows.reduce((s, r) => s + Math.max(0, r.value), 0) || 1;
  const top = Math.max(...shown.map((r) => r.value), 1);
  if (!shown.length) return <div className="empty">Sin datos</div>;
  return (
    <div className="bars" role="list">
      {shown.map((r) => (
        <div className="bar-row" key={r.label} role="listitem" title={`${labeler(r.label)}: ${f.m(r.value)} (${pct((r.value / total) * 100, f.locale, { decimals: 1 })})`}>
          <span className="lbl">{labeler(r.label)}</span>
          <span className="track"><span className="fill" style={{ display: "block", width: `${(Math.max(0, r.value) / top) * 100}%`, background: t.seq[4] }} /></span>
          <span className="num small">
            <span className="money">{f.m(r.value, true)}</span> <span className="muted">· {pct((r.value / total) * 100, f.locale, { decimals: 1 })}</span>
          </span>
        </div>
      ))}
    </div>
  );
}

// ── tall segmented bar (≤ 6 parts + Otros), legend kept ─────────────────────

export function SegmentedBar({ items, labeler = (k: string) => k }: { items: Record<string, number>; labeler?: (k: string) => string }) {
  const t = useTokens();
  const f = useFormatters();
  const rows = Object.entries(items).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
  const parts = rows.slice(0, 6);
  const rest = rows.slice(6).reduce((s, [, v]) => s + v, 0);
  if (rest > 0) parts.push(["Otros", rest]);
  const total = parts.reduce((s, [, v]) => s + v, 0) || 1;
  const color = (i: number, k: string) => (k === "Otros" ? t.ink2 : t.cat[i]);
  return (
    <div>
      <div className="segbar" role="img" aria-label="Distribución">
        {parts.map(([k, v], i) => (
          <div key={k} style={{ width: `${(v / total) * 100}%`, background: color(i, k) }} title={`${labeler(k)}: ${f.m(v)} (${pct((v / total) * 100, f.locale, { decimals: 1 })})`} />
        ))}
      </div>
      <div className="legend" style={{ flexDirection: "column", gap: 4 }}>
        {parts.map(([k, v], i) => (
          <span key={k} className="key" style={{ justifyContent: "space-between", width: "100%" }}>
            <span className="key"><span className="sw" style={{ background: color(i, k) }} />{labeler(k)}</span>
            <span className="num"><span className="money">{f.m(v, true)}</span> · {pct((v / total) * 100, f.locale, { decimals: 1 })}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

// ── monthly returns heatmap (diverging, grey midpoint) ──────────────────────

export function ReturnsHeatmap({ monthly, yearly }: { monthly: Record<string, number>; yearly?: Record<string, number> }) {
  const t = useTokens();
  const { locale } = usePrefs();
  const years = Array.from(new Set(Object.keys(monthly).map((k) => k.slice(0, 4)))).sort().reverse();
  const vals = Object.values(monthly).filter(Number.isFinite);
  const max = Math.max(2, ...vals.map(Math.abs));
  const months = Array.from({ length: 12 }, (_, i) => new Date(2000, i, 1).toLocaleDateString(locale, { month: "short" }));
  const textOn = (bg: string) => {
    const n = parseInt(bg.replace("#", ""), 16);
    const l = 0.299 * ((n >> 16) & 255) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255);
    return l > 150 ? "#191919" : "#ffffff";
  };
  if (!years.length) return <div className="empty">Sin datos</div>;
  return (
    <div className="table-wrap">
      <table className="heatmap">
        <thead>
          <tr><th>Año</th>{months.map((m) => <th key={m}>{m}</th>)}<th>Año</th></tr>
        </thead>
        <tbody>
          {years.map((y) => (
            <tr key={y}>
              <td className="year">{y}</td>
              {months.map((_, i) => {
                const k = `${y}-${String(i + 1).padStart(2, "0")}`;
                const v = monthly[k];
                if (v === undefined || v === null) return <td key={k} />;
                const bg = diverging(t, v, max);
                return (
                  <td key={k} className="cell" style={{ background: bg, color: textOn(bg) }} title={`${monthLabel(k, locale)}: ${pct(v, locale, { sign: true })}`}>
                    {v.toFixed(1)}
                  </td>
                );
              })}
              <td className="cell year">{yearly?.[y] !== undefined ? pct(yearly[y], locale, { sign: true, decimals: 1 }) : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="small muted">Rentabilidad mensual ponderada por tiempo (TWR), en %. Azul = positivo, rojo = negativo, gris ≈ 0.</p>
    </div>
  );
}

// ── vertical bars: stacked or grouped categorical series ────────────────────

export function BarSeries({ labels, series, stacked, height = 240, isMonth = true, signedColors }: {
  labels: string[]; series: { name: string; values: number[]; color?: string }[]; stacked?: boolean; height?: number; isMonth?: boolean; signedColors?: boolean;
}) {
  const t = useTokens();
  const f = useFormatters();
  const { locale } = usePrefs();
  const xl = labels.map((l) => (isMonth && /^\d{4}-\d{2}$/.test(l) ? monthLabel(l, locale) : l));
  const options = baseOptions(t, { yFmt: (v) => (f.privacy ? "" : f.m(v, true)), stacked, beginAtZero: true, xMax: 12 }) as ChartOptions<"bar">;
  options.plugins!.tooltip!.callbacks = { label: (c) => ` ${c.dataset.label}: ${f.m(Number(c.parsed.y))}` };
  const colors = series.map((s, i) => s.color || t.cat[i]);
  const data = {
    labels: xl,
    datasets: series.map((s, i) => ({
      label: s.name, data: s.values,
      backgroundColor: signedColors && series.length === 1 ? s.values.map((v) => (v >= 0 ? t.cat[0] : t.cat[7])) : colors[i],
      borderColor: t.surface, borderWidth: stacked ? { top: 2, bottom: 0, left: 0, right: 0 } : 0,
      borderRadius: !stacked || i === series.length - 1 ? 4 : 0, borderSkipped: "bottom" as const,
      maxBarThickness: 28, categoryPercentage: 0.75, barPercentage: 0.9,
    })),
  };
  return (
    <ChartFrame
      height={height}
      ariaLabel={series.map((s) => s.name).join(", ")}
      legend={series.length > 1 ? series.map((s, i) => ({ label: s.name, color: colors[i] })) : undefined}
      chart={<Bar data={data} options={options} />}
      table={<SimpleTable head={["", ...series.map((s) => s.name)]} rows={xl.map((l, i) => [l, ...series.map((s) => f.m(s.values[i] ?? 0))])} />}
    />
  );
}

// ── Monte Carlo fan chart ───────────────────────────────────────────────────

export interface Band { year: number; p5: number; p25: number; p50: number; p75: number; p95: number; p50_real?: number }
export function FanChart({ bands, height = 280, goal }: { bands: Band[]; height?: number; goal?: number | null }) {
  const t = useTokens();
  const f = useFormatters();
  const labels = bands.map((b) => `Año ${b.year}`);
  const options = baseOptions(t, { yFmt: (v) => (f.privacy ? "" : f.m(v, true)) }) as ChartOptions<"line">;
  options.plugins!.tooltip!.callbacks = { label: (c) => ` ${c.dataset.label}: ${f.m(Number(c.parsed.y))}` };
  options.plugins!.tooltip!.filter = (c) => !String(c.dataset.label).startsWith("_");
  const ds = (label: string, key: keyof Band, extra: object) => ({ label, data: bands.map((b) => Number(b[key] ?? NaN)), pointRadius: 0, borderWidth: 0, ...extra });
  const outer = alpha(t.seq[4], 0.14), inner = alpha(t.seq[4], 0.3);
  const data = {
    labels,
    datasets: [
      ds("Percentil 5", "p5", { borderColor: "transparent", fill: false }),
      ds("Percentil 95", "p95", { borderColor: "transparent", backgroundColor: outer, fill: 0 }),
      ds("Percentil 25", "p25", { borderColor: "transparent", fill: false }),
      ds("Percentil 75", "p75", { borderColor: "transparent", backgroundColor: inner, fill: 2 }),
      ds("Mediana", "p50", { borderColor: t.seq[6], borderWidth: 2, pointHoverRadius: 4 }),
      ...(bands[0]?.p50_real !== undefined ? [ds("Mediana en euros de hoy", "p50_real", { borderColor: t.ink2, borderWidth: 2, borderDash: [5, 4] })] : []),
      ...(goal ? [{ label: "Objetivo", data: bands.map(() => goal), borderColor: t.cat[1], borderWidth: 2, borderDash: [2, 3], pointRadius: 0 }] : []),
    ],
  };
  return (
    <ChartFrame
      height={height}
      ariaLabel="Simulación Monte Carlo: bandas de percentiles"
      legend={[
        { label: "Rango 5–95 %", color: outer },
        { label: "Rango 25–75 %", color: inner },
        { label: "Mediana", color: t.seq[6], kind: "line" },
        ...(bands[0]?.p50_real !== undefined ? [{ label: "Mediana real (descontada inflación)", color: t.ink2, kind: "dash" as const }] : []),
        ...(goal ? [{ label: "Objetivo", color: t.cat[1], kind: "dash" as const }] : []),
      ]}
      chart={<Line data={data} options={options} />}
      table={<SimpleTable head={["Año", "P5", "P25", "Mediana", "P75", "P95"]} rows={bands.map((b) => [b.year, f.m(b.p5), f.m(b.p25), f.m(b.p50), f.m(b.p75), f.m(b.p95)])} />}
    />
  );
}

// ── generic multi-line (projection: nominal vs real vs contributed) ─────────

export function MultiLine({ labels, series, height = 260 }: { labels: string[]; series: { name: string; values: number[]; dashed?: boolean }[]; height?: number }) {
  const t = useTokens();
  const f = useFormatters();
  const options = baseOptions(t, { yFmt: (v) => (f.privacy ? "" : f.m(v, true)) }) as ChartOptions<"line">;
  options.plugins!.tooltip!.callbacks = { label: (c) => ` ${c.dataset.label}: ${f.m(Number(c.parsed.y))}` };
  const colors = series.map((_, i) => t.cat[i]);
  const data = {
    labels,
    datasets: series.map((s, i) => ({ label: s.name, data: s.values, borderColor: colors[i], backgroundColor: colors[i], borderWidth: 2, borderDash: s.dashed ? [5, 4] : undefined, pointRadius: 0, pointHoverRadius: 4 })),
  };
  return (
    <ChartFrame
      height={height}
      ariaLabel={series.map((s) => s.name).join(", ")}
      legend={series.map((s, i) => ({ label: s.name, color: colors[i], kind: s.dashed ? "dash" : "line" }))}
      chart={<Line data={data} options={options} />}
      table={<SimpleTable head={["", ...series.map((s) => s.name)]} rows={labels.map((l, i) => [l, ...series.map((s) => f.m(s.values[i] ?? 0))])} />}
    />
  );
}

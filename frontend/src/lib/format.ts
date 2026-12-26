// Locale-aware formatting. Amounts arrive from the API as JSON numbers (Decimal → float on the server).

export type Num = number | string | null | undefined;

export function toNum(v: Num): number | null {
  if (v === null || v === undefined || v === "") return null;
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? n : null;
}

const cache = new Map<string, Intl.NumberFormat>();
function nf(locale: string, opts: Intl.NumberFormatOptions): Intl.NumberFormat {
  const k = locale + JSON.stringify(opts);
  let f = cache.get(k);
  if (!f) {
    f = new Intl.NumberFormat(locale, opts);
    cache.set(k, f);
  }
  return f;
}

export function money(v: Num, currency = "EUR", locale = "es-ES", opts: { compact?: boolean; decimals?: number } = {}) {
  const n = toNum(v);
  if (n === null) return "—";
  const decimals = opts.decimals ?? (opts.compact ? 1 : 2);
  try {
    return nf(locale, {
      style: "currency",
      currency,
      notation: opts.compact && Math.abs(n) >= 10_000 ? "compact" : "standard",
      minimumFractionDigits: opts.compact && Math.abs(n) >= 10_000 ? 0 : decimals,
      maximumFractionDigits: decimals,
    }).format(n);
  } catch {
    return `${number(n, locale, decimals)} ${currency}`;
  }
}

export function number(v: Num, locale = "es-ES", decimals = 2) {
  const n = toNum(v);
  if (n === null) return "—";
  return nf(locale, { minimumFractionDigits: 0, maximumFractionDigits: decimals }).format(n);
}

export function pct(v: Num, locale = "es-ES", opts: { sign?: boolean; decimals?: number } = {}) {
  const n = toNum(v);
  if (n === null) return "—";
  const s = nf(locale, {
    minimumFractionDigits: opts.decimals ?? 2,
    maximumFractionDigits: opts.decimals ?? 2,
    signDisplay: opts.sign ? "exceptZero" : "auto",
  }).format(n);
  return `${s} %`;
}

export function date(v: string | null | undefined, locale = "es-ES", opts: Intl.DateTimeFormatOptions = {}) {
  if (!v) return "—";
  const d = new Date(v.length === 10 ? `${v}T12:00:00` : v);
  if (Number.isNaN(d.getTime())) return v;
  return d.toLocaleDateString(locale, { day: "2-digit", month: "2-digit", year: "numeric", ...opts });
}

export function monthLabel(ym: string, locale = "es-ES") {
  const [y, m] = ym.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString(locale, { month: "short", year: "2-digit" });
}

export const today = () => new Date().toISOString().slice(0, 10);

export function sign(v: Num): "pos" | "neg" | "zero" {
  const n = toNum(v) ?? 0;
  return n > 0 ? "pos" : n < 0 ? "neg" : "zero";
}

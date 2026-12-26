// Types derived from real API responses (demo dataset). Amounts are JSON numbers.

export interface Me {
  id: number; email: string; display_name: string; role: "owner" | "member" | "viewer";
  household_id: number; household: { id: number; name: string; base_currency: string };
  tax_residence: string; totp_enabled: boolean; locale: string; settings: Record<string, unknown>;
  last_login_at?: string; created_at?: string;
}

export interface Member { id: number; email: string; display_name: string; role: string; tax_residence: string; totp_enabled: boolean }
export interface Household { id: number; name: string; base_currency: string; settings: Record<string, unknown>; members: Member[] }

export interface Account {
  id: number; name: string; type: string; institution: string | null; currency: string; country: string;
  track_cash: boolean; params: Record<string, unknown>; color: string | null; archived: boolean; notes: string | null;
  iban_masked: string | null; owners: { user_id: number; share: number }[]; value_base?: number;
  cash?: Record<string, number>; assets_count?: number; opened_at?: string | null;
}

export interface Asset {
  id: number; account_id: number; account_name?: string; kind: string; asset_class: string; name: string;
  symbol: string | null; isin: string | null; currency: string; price_source: string; params: Record<string, unknown>;
  country: string | null; region: string | null; sector: string | null; risk_level: number | null;
  liquidity: string | null; ter: number | null; listed: boolean; transfer_eligible: boolean; needs_review: boolean;
  archived: boolean; notes: string | null; valuation_method: string;
}

export interface Holding {
  asset_id: number; account_id: number; account_name: string; institution: string | null; name: string; kind: string;
  asset_class: string; symbol: string | null; isin: string | null; currency: string; quantity: number;
  price: number | null; price_currency: string; price_source: string | null; as_of: string | null; status: string;
  value: number; value_base: number; cost_base: number; cost_known: boolean; unrealized_base: number;
  unrealized_pct: number | null; realized_base: number; income_base: number; total_return_base: number;
  xirr_pct: number | null; day_change_base: number; country: string | null; sector: string | null;
  liquidity: string; risk_level: number | null; ter: number | null; maturity_date: string | null;
  is_liability: boolean; needs_review: boolean; closed: boolean; share: number;
}

export interface CashRow {
  account_id: number; account_name: string; institution: string | null; account_type: string; currency: string;
  balance: number; value_base: number; tae: number | null; account_country: string;
}

export interface Summary {
  date: string; base: string; assets_total: number; liabilities_total: number; net_worth: number; invested: number;
  unrealized: number; day_change: number; day_change_pct: number; cash_total: number; realized_total: number;
  income_total: number; net_contributions: number; stale_assets: string[];
  breakdowns: Record<string, Record<string, number>>;
}

export interface Goal {
  id: number; name: string; kind: string; target: number; current: number; progress_pct: number;
  target_date: string | null; months_left: number | null; monthly_needed: number | null; on_track: boolean;
  monthly_contribution: number | null; notes: string | null; color: string | null;
}

export interface CalendarEvent { date: string; title: string; type: string; estimated: boolean; amount?: number; currency?: string }

export interface Dashboard {
  summary: Summary; holdings: Holding[]; cash: CashRow[]; movers: Holding[]; goals: Goal[];
  emergency_fund: { months_covered: number | null; target_months: number; target_amount: number; gap: number; status: "ok" | "low" | "critical" | null };
  cashflow_recent: { total_income: number; total_expense: number; savings_rate_pct: number | null; avg_monthly_expense: number };
  unread_alerts: number; upcoming: CalendarEvent[];
}

export interface Transaction {
  id: number; account_id: number; asset_id: number | null; asset_name: string | null; date: string; type: string;
  quantity: number | null; price: number | null; amount: number; fee: number; tax_withheld: number;
  tax_withheld_foreign: number; currency: string; fx_rate: number | null; description: string | null;
  counterparty: string | null; category_id: number | null; link_id: string | null; needs_review: boolean;
  notes: string | null; import_batch_id: number | null; document_id: number | null; source_country: string | null;
}

export interface Category { id: number; name: string; kind: string; icon: string | null; color: string | null; parent_id: number | null }

export interface Enums {
  account_types: string[];
  asset_kinds: Record<string, { asset_class: string; valuation: string }>;
  tx_types: string[];
  [k: string]: unknown;
}

export interface PeriodReturn { return_pct: number | null; annualized_pct: number | null }

export interface Performance {
  empty: boolean; start?: string; end?: string;
  twr_index?: { date: string; value: number }[];
  net_worth?: { date: string; net_worth: number; assets: number; liabilities: number; invested: number; flow: number; by_class: Record<string, number> }[];
  periods?: Record<string, PeriodReturn>; calendar?: Record<string, number>; monthly?: Record<string, number>;
  xirr_pct?: number | null; net_contributions?: number;
  risk?: { volatility_pct: number | null; sharpe: number | null; sortino: number | null; max_drawdown_pct: number | null; current_drawdown_pct: number | null; peak_date?: string; trough_date?: string; risk_free_pct: number };
  real_return_pct?: number; inflation_period_pct?: number; inflation_yoy_pct?: number | null;
  benchmark?: { symbol: string; name?: string; index?: { date: string; value: number }[]; periods?: Record<string, PeriodReturn>; error?: string };
}

export interface Disposal {
  date: string; name: string; key: string; category: string; qty: number; proceeds_eur: number; cost_eur: number;
  gain_eur: number; deferred_loss: number; released_loss: number; computable_gain: number; account_name: string;
  note: string | null; needs_review?: boolean;
}

export interface TaxReport {
  year: number;
  rules: { rules_year: number; verified: boolean; sources: string[]; foral_supported: boolean; savings_brackets: { up_to: number | null; rate: number }[] };
  rcm: { dividends: number; interest: number; transmission: number; deductible_expenses: number; net: number };
  gp: { gains: number; losses: number; net: number; deferred_this_year: number; released_this_year: number; pending_deferred_total: number };
  compensation: Record<string, unknown>;
  base_ahorro: number; cuota_ahorro: number; average_rate_pct: number;
  double_taxation: { rows: { date: string; name: string; country: string; gross: number; withheld_foreign: number; treaty_rate: number; treaty_cap: number; recoverable_abroad: number }[]; deduction: number; recoverable_abroad: number };
  withholdings: number; result_estimate: number;
  general_base_items: Record<string, number>;
  income_rows: { date: string; type: string; category: string; name: string; gross: number; withheld_es: number; withheld_foreign: number; fee: number; country: string | null; account: string | null }[];
  disposals: Disposal[]; warnings: string[];
  open_lots: { key: string; name: string; acq_date: string; qty: number; cost_eur: number; deferred_loss: number; needs_review: boolean }[];
  carryforwards_in: { origin_year: number; kind: string; amount: number }[];
  casillas: Record<string, { apartado: string; casilla: string | null } | string>;
  tax_residence: string;
}

export interface ChecklistItem { key: string; title: string; help: string; done: boolean; notes: string | null; documents: { id: number; title: string }[]; account_id?: number; asset_id?: number }

export interface DocumentRow {
  id: number; title: string; filename: string; mime: string; size: number; category: string | null;
  tax_year: number | null; account_id: number | null; asset_id: number | null; checklist_key: string | null;
  notes: string | null; created_at: string;
}

export interface ListResp<T> { items: T[]; total: number }

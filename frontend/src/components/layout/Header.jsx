import { useLocation } from "react-router-dom";

const PAGE_TITLES = {
  "/": "Dashboard",
  "/portfolio": "Portfolio",
};

export default function Header({ onRefresh, loading, dark, onToggleDark, currency, onCurrencyChange }) {
  const location = useLocation();
  const title = PAGE_TITLES[location.pathname] ?? "InvestDashboard";

  const now = new Date().toLocaleDateString("en-GB", {
    weekday: "long", year: "numeric", month: "long", day: "numeric",
  });

  return (
    <header style={{
      height: "64px",
      background: "var(--color-surface)",
      borderBottom: "1px solid var(--color-border)",
      display: "flex", alignItems: "center", justifyContent: "space-between",
      padding: "0 32px", flexShrink: 0,
    }}>
      <div>
        <h1 style={{ fontSize: "16px", fontWeight: 600, color: "var(--color-text-primary)" }}>
          {title}
        </h1>
        <p style={{ fontSize: "12px", color: "var(--color-text-muted)" }}>{now}</p>
      </div>

      <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
        <select
          className="input"
          value={currency}
          onChange={(e) => onCurrencyChange(e.target.value)}
          style={{ fontSize: "12px", padding: "4px 8px", width: "80px" }}
          title="Display currency"
        >
          {["USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD"].map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>

        <button
          className="btn btn-secondary"
          onClick={onToggleDark}
          aria-label="Toggle dark mode"
          style={{ padding: "6px 10px", fontSize: "14px" }}
        >
          {dark ? "☀" : "☾"}
        </button>

        <button
          className="btn btn-secondary"
          onClick={onRefresh}
          disabled={loading}
          aria-label="Refresh data"
        >
          {loading ? "Loading…" : "↻ Refresh"}
        </button>
      </div>
    </header>
  );
}

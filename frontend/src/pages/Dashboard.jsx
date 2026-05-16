import { useState } from "react";
import MetricCard from "../components/dashboard/MetricCard";
import PortfolioTable from "../components/dashboard/PortfolioTable";
import PerformanceChart from "../components/dashboard/PerformanceChart";
import AllocationChart from "../components/dashboard/AllocationChart";
import PortfolioHistoryChart from "../components/dashboard/PortfolioHistoryChart";
import FundamentalsCard from "../components/dashboard/FundamentalsCard";
import NewsPanel from "../components/dashboard/NewsPanel";
import DividendsPanel from "../components/dashboard/DividendsPanel";
import EarningsPanel from "../components/dashboard/EarningsPanel";
import AnalystCard from "../components/dashboard/AnalystCard";
import { usePerformance } from "../hooks/usePerformance";
import { usePortfolio } from "../hooks/usePortfolio";
import { useCurrency } from "../App";

function fmt(num) {
  if (num == null) return "—";
  return Number(num).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

const DETAIL_TABS = ["Fundamentals", "Analyst", "Earnings", "Dividends", "News"];

export default function Dashboard() {
  const { metrics, loading: perfLoading } = usePerformance();
  const { assets, loading: portLoading, removeAsset } = usePortfolio();
  const { currency, convert } = useCurrency();
  const [selectedTicker, setSelectedTicker] = useState(null);
  const [activeTab, setActiveTab] = useState("Fundamentals");

  const loading = perfLoading || portLoading;
  const pnlSign = metrics?.pnl_pct > 0 ? "+" : "";
  const activeTicker = selectedTicker ?? assets[0]?.ticker ?? null;

  // Helper: convert a USD value and format it with the currency symbol
  function fmtC(usdValue) {
    if (usdValue == null) return "—";
    return `${currency} ${fmt(convert(usdValue))}`;
  }

  // Convert all assets for the table (so PortfolioTable sees converted values)
  const convertedAssets = (metrics?.assets ?? assets).map((a) => ({
    ...a,
    current_price: convert(a.current_price),
    current_value: convert(a.current_value ?? a.avg_cost * a.quantity),
    invested_value: convert(a.invested_value ?? a.avg_cost * a.quantity),
    avg_cost: convert(a.avg_cost),
    pnl_abs: convert(a.pnl_abs),
  }));

  return (
    <div className="page-body">

      {/* KPI row */}
      <div className="metrics-grid">
        <MetricCard
          title="Total Value"
          value={metrics ? fmtC(metrics.total_value) : loading ? "Loading…" : "—"}
        />
        <MetricCard
          title="Capital Invested"
          value={metrics ? fmtC(metrics.total_invested) : loading ? "Loading…" : "—"}
        />
        <MetricCard
          title={`Total P&L (${currency})`}
          value={metrics ? convert(metrics.pnl_abs) : null}
          sub={metrics ? `${pnlSign}${fmt(metrics.pnl_pct)}% since avg cost` : loading ? "Loading…" : "—"}
          type="pnl"
        />
        <MetricCard
          title="Best Today"
          value={metrics?.best_today ? metrics.best_today.ticker : "—"}
          sub={metrics?.best_today ? `+${fmt(metrics.best_today.change_pct_today)}%` : ""}
        />
        <MetricCard
          title="Largest Holding"
          value={metrics?.largest_holding ? metrics.largest_holding.ticker : "—"}
          sub={metrics?.largest_holding ? `${fmt(metrics.largest_holding.weight)}% of portfolio` : ""}
        />
      </div>

      {/* Portfolio evolution */}
      <div style={{ marginBottom: "16px" }}>
        <PortfolioHistoryChart convert={convert} currency={currency} />
      </div>

      {/* Price history + Allocation */}
      <div className="charts-grid" style={{ marginBottom: "16px" }}>
        <PerformanceChart assets={assets} currency={currency} convert={convert} />
        <AllocationChart assets={convertedAssets} />
      </div>

      {/* Holdings table */}
      <div className="page-header">
        <h2 style={{ fontSize: "16px", fontWeight: 600 }}>Holdings</h2>
        {assets.length > 0 && (
          <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
            <span style={{ fontSize: "12px", color: "var(--color-text-muted)" }}>Details for:</span>
            <select
              className="input chart-ticker-select"
              value={activeTicker ?? ""}
              onChange={(e) => setSelectedTicker(e.target.value)}
            >
              {assets.map((a) => (
                <option key={a.ticker} value={a.ticker}>{a.ticker} — {a.name}</option>
              ))}
            </select>
          </div>
        )}
      </div>

      <PortfolioTable assets={convertedAssets} onDelete={removeAsset} currency={currency} />

      {/* Asset detail tabs */}
      {activeTicker && (
        <div style={{ marginTop: "24px" }}>
          <div style={{
            display: "flex", gap: "0", borderBottom: "1px solid var(--color-border)",
            marginBottom: "16px",
          }}>
            {DETAIL_TABS.map((tab) => (
              <button
                key={tab}
                onClick={() => setActiveTab(tab)}
                style={{
                  padding: "8px 18px", fontSize: "13px", fontWeight: 500,
                  border: "none", background: "transparent", cursor: "pointer",
                  color: activeTab === tab ? "var(--color-accent)" : "var(--color-text-muted)",
                  borderBottom: activeTab === tab ? "2px solid var(--color-accent)" : "2px solid transparent",
                  marginBottom: "-1px", transition: "all 0.12s",
                }}
              >
                {tab}
              </button>
            ))}
          </div>

          {activeTab === "Fundamentals" && <FundamentalsCard ticker={activeTicker} />}
          {activeTab === "Analyst" && <AnalystCard ticker={activeTicker} />}
          {activeTab === "Earnings" && <EarningsPanel ticker={activeTicker} />}
          {activeTab === "Dividends" && <DividendsPanel ticker={activeTicker} />}
          {activeTab === "News" && <NewsPanel />}
        </div>
      )}
    </div>
  );
}

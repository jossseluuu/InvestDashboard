import { useState, useEffect } from "react";
import client from "../../api/client";

function fmt(num, decimals = 2) {
  if (num == null || num === 0) return "—";
  return Number(num).toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function fmtMarketCap(num) {
  if (!num) return "—";
  if (num >= 1e12) return `$${(num / 1e12).toFixed(2)}T`;
  if (num >= 1e9) return `$${(num / 1e9).toFixed(2)}B`;
  if (num >= 1e6) return `$${(num / 1e6).toFixed(2)}M`;
  return `$${num.toLocaleString()}`;
}

function Row({ label, value }) {
  return (
    <div style={{
      display: "flex", justifyContent: "space-between", alignItems: "center",
      padding: "8px 0", borderBottom: "1px solid var(--color-border)",
    }}>
      <span style={{ fontSize: "12px", color: "var(--color-text-muted)" }}>{label}</span>
      <span style={{ fontSize: "13px", fontWeight: 500 }}>{value}</span>
    </div>
  );
}

export default function FundamentalsCard({ ticker }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!ticker) return;
    setLoading(true);
    setError(null);
    setData(null);
    client.get(`/market/fundamentals/${ticker}`)
      .then((res) => setData(res.data.data))
      .catch((err) => setError(err.response?.data?.error ?? "Failed to load fundamentals"))
      .finally(() => setLoading(false));
  }, [ticker]);

  return (
    <div className="card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "16px" }}>
        <p className="card-title" style={{ margin: 0 }}>Fundamentals</p>
        {data?.sector && (
          <span style={{ fontSize: "11px", color: "var(--color-text-muted)" }}>{data.sector}</span>
        )}
      </div>

      {loading && <div className="state-center" style={{ padding: "24px" }}>Loading…</div>}
      {error && <p style={{ color: "var(--color-danger)", fontSize: "13px" }}>{error}</p>}

      {data && (
        <div>
          <Row label="Market Cap" value={fmtMarketCap(data.market_cap)} />
          <Row label="52W High" value={data.week_52_high ? `$${fmt(data.week_52_high)}` : "—"} />
          <Row label="52W Low" value={data.week_52_low ? `$${fmt(data.week_52_low)}` : "—"} />
          <Row label="P/E Ratio" value={fmt(data.pe_ratio)} />
          <Row label="EPS" value={data.eps ? `$${fmt(data.eps)}` : "—"} />
          <Row label="Dividend Yield" value={data.dividend_yield ? `${(data.dividend_yield * 100).toFixed(2)}%` : "—"} />
          <Row label="Beta" value={fmt(data.beta)} />
          <Row label="Exchange" value={data.exchange ?? "—"} />
          {data.description && (
            <p style={{
              marginTop: "12px", fontSize: "12px", color: "var(--color-text-muted)",
              lineHeight: 1.5, display: "-webkit-box", WebkitLineClamp: 3,
              WebkitBoxOrient: "vertical", overflow: "hidden",
            }}>
              {data.description}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

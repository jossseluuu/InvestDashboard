import { useState, useEffect } from "react";
import client from "../../api/client";

const REC_COLORS = {
  "strong_buy": "#16A34A",
  "buy": "#22C55E",
  "hold": "#D97706",
  "sell": "#EF4444",
  "strong_sell": "#DC2626",
  "underperform": "#EF4444",
  "outperform": "#22C55E",
  "neutral": "#9CA3AF",
};

function fmt(num, decimals = 2) {
  if (num == null) return "—";
  return Number(num).toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

function Row({ label, value, color }) {
  return (
    <div style={{
      display: "flex", justifyContent: "space-between", alignItems: "center",
      padding: "8px 0", borderBottom: "1px solid var(--color-border)",
    }}>
      <span style={{ fontSize: "12px", color: "var(--color-text-muted)" }}>{label}</span>
      <span style={{ fontSize: "13px", fontWeight: 500, color: color ?? "var(--color-text-primary)" }}>{value}</span>
    </div>
  );
}

export default function AnalystCard({ ticker }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!ticker) return;
    setLoading(true);
    setError(null);
    client.get(`/market/recommendations/${ticker}`)
      .then((res) => setData(res.data.data))
      .catch((err) => setError(err.response?.data?.error ?? "Failed to load recommendations"))
      .finally(() => setLoading(false));
  }, [ticker]);

  const recColor = data?.recommendation ? REC_COLORS[data.recommendation.toLowerCase()] : undefined;
  const upside = data?.target_price_mean && data?.current_price
    ? ((data.target_price_mean - data.current_price) / data.current_price * 100)
    : null;

  return (
    <div className="card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "16px" }}>
        <p className="card-title" style={{ margin: 0 }}>Analyst Ratings</p>
        {data?.recommendation && (
          <span style={{
            fontSize: "11px", fontWeight: 600, padding: "3px 10px",
            borderRadius: "999px", background: `${recColor}18`, color: recColor,
            textTransform: "uppercase", letterSpacing: "0.05em",
          }}>
            {data.recommendation.replace("_", " ")}
          </span>
        )}
      </div>

      {loading && <div className="state-center" style={{ padding: "24px" }}>Loading…</div>}
      {error && <p style={{ color: "var(--color-danger)", fontSize: "13px" }}>{error}</p>}

      {data && (
        <>
          <Row label="Analysts" value={data.number_of_analysts ?? "—"} />
          <Row label="Current Price" value={data.current_price ? `$${fmt(data.current_price)}` : "—"} />
          <Row label="Target (mean)" value={data.target_price_mean ? `$${fmt(data.target_price_mean)}` : "—"} />
          <Row label="Target (high)" value={data.target_price_high ? `$${fmt(data.target_price_high)}` : "—"}
            color="var(--color-success)" />
          <Row label="Target (low)" value={data.target_price_low ? `$${fmt(data.target_price_low)}` : "—"}
            color="var(--color-danger)" />
          {upside != null && (
            <Row
              label="Upside potential"
              value={`${upside > 0 ? "+" : ""}${fmt(upside, 1)}%`}
              color={upside > 0 ? "var(--color-success)" : "var(--color-danger)"}
            />
          )}

          {/* Recommendation trend bar chart */}
          {data.trend?.length > 0 && (
            <div style={{ marginTop: "16px" }}>
              <p style={{ fontSize: "11px", color: "var(--color-text-muted)", marginBottom: "8px", textTransform: "uppercase", letterSpacing: "0.05em" }}>
                Consensus trend
              </p>
              {data.trend.slice(0, 3).map((t, i) => {
                const total = t.strong_buy + t.buy + t.hold + t.sell + t.strong_sell || 1;
                return (
                  <div key={i} style={{ marginBottom: "10px" }}>
                    <p style={{ fontSize: "11px", color: "var(--color-text-muted)", marginBottom: "4px" }}>{t.period}</p>
                    <div style={{ display: "flex", height: "8px", borderRadius: "4px", overflow: "hidden", gap: "1px" }}>
                      {[
                        { key: "strong_buy", color: "#16A34A", val: t.strong_buy },
                        { key: "buy", color: "#22C55E", val: t.buy },
                        { key: "hold", color: "#D97706", val: t.hold },
                        { key: "sell", color: "#EF4444", val: t.sell },
                        { key: "strong_sell", color: "#DC2626", val: t.strong_sell },
                      ].filter(s => s.val > 0).map((s) => (
                        <div key={s.key} title={`${s.key}: ${s.val}`}
                          style={{ flex: s.val / total, background: s.color, minWidth: "2px" }} />
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
}

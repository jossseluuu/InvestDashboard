import { useState, useEffect } from "react";
import client from "../../api/client";

function fmt(num, decimals = 2) {
  if (num == null) return "—";
  return Number(num).toFixed(decimals);
}

export default function EarningsPanel({ ticker }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!ticker) return;
    setLoading(true);
    setError(null);
    client.get(`/market/earnings/${ticker}`)
      .then((res) => setData(res.data.data))
      .catch((err) => setError(err.response?.data?.error ?? "Failed to load earnings"))
      .finally(() => setLoading(false));
  }, [ticker]);

  return (
    <div className="card">
      <p className="card-title">Earnings Calendar</p>

      {loading && <div className="state-center" style={{ padding: "24px" }}>Loading…</div>}
      {error && <p style={{ color: "var(--color-danger)", fontSize: "13px" }}>{error}</p>}

      {data && (
        <>
          {data.next_earnings_date && (
            <div style={{
              background: "rgba(37,99,235,0.06)", border: "1px solid rgba(37,99,235,0.15)",
              borderRadius: "8px", padding: "10px 14px", marginBottom: "16px",
              display: "flex", alignItems: "center", gap: "8px",
            }}>
              <span style={{ fontSize: "12px", color: "var(--color-text-muted)" }}>Next earnings:</span>
              <span style={{ fontSize: "13px", fontWeight: 600, color: "var(--color-accent)" }}>
                {data.next_earnings_date}
              </span>
            </div>
          )}

          {data.history?.length > 0 ? (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Quarter</th>
                  <th style={{ textAlign: "right" }}>Estimate</th>
                  <th style={{ textAlign: "right" }}>Actual</th>
                  <th style={{ textAlign: "right" }}>Surprise</th>
                </tr>
              </thead>
              <tbody>
                {data.history.map((e, i) => {
                  const surprise = e.surprise_pct;
                  const cls = surprise > 0 ? "pnl-positive" : surprise < 0 ? "pnl-negative" : "pnl-neutral";
                  return (
                    <tr key={i}>
                      <td style={{ padding: "10px 12px", fontSize: "13px" }}>{e.date ?? "—"}</td>
                      <td style={{ padding: "10px 12px", textAlign: "right", fontSize: "13px" }}>${fmt(e.eps_estimate)}</td>
                      <td style={{ padding: "10px 12px", textAlign: "right", fontSize: "13px", fontWeight: 500 }}>${fmt(e.eps_actual)}</td>
                      <td className={cls} style={{ padding: "10px 12px", textAlign: "right", fontSize: "13px" }}>
                        {surprise != null ? `${surprise > 0 ? "+" : ""}${fmt(surprise)}%` : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ) : (
            <p style={{ fontSize: "13px", color: "var(--color-text-muted)" }}>No earnings history available.</p>
          )}
        </>
      )}
    </div>
  );
}

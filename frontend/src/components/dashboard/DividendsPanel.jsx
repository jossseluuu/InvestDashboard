import { useState, useEffect } from "react";
import client from "../../api/client";

export default function DividendsPanel({ ticker }) {
  const [data, setData] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!ticker) return;
    setLoading(true);
    setError(null);
    client.get(`/market/dividends/${ticker}`)
      .then((res) => setData(res.data.data ?? []))
      .catch((err) => setError(err.response?.data?.error ?? "Failed to load dividends"))
      .finally(() => setLoading(false));
  }, [ticker]);

  return (
    <div className="card">
      <p className="card-title">Dividend History</p>
      {loading && <div className="state-center" style={{ padding: "24px" }}>Loading…</div>}
      {error && <p style={{ color: "var(--color-danger)", fontSize: "13px" }}>{error}</p>}
      {!loading && !error && data.length === 0 && (
        <p style={{ color: "var(--color-text-muted)", fontSize: "13px" }}>No dividend history found.</p>
      )}
      {data.length > 0 && (
        <table className="data-table" style={{ marginTop: "8px" }}>
          <thead>
            <tr>
              <th>Date</th>
              <th style={{ textAlign: "right" }}>Dividend / Share</th>
            </tr>
          </thead>
          <tbody>
            {data.map((d, i) => (
              <tr key={i}>
                <td style={{ padding: "10px 12px", fontSize: "13px" }}>{d.date}</td>
                <td style={{ padding: "10px 12px", textAlign: "right", fontSize: "13px", fontWeight: 500 }}>
                  ${Number(d.dividend).toFixed(4)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

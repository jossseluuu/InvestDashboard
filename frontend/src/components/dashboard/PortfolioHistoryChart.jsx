import { useState, useEffect } from "react";
import {
  Chart as ChartJS,
  CategoryScale, LinearScale,
  PointElement, LineElement,
  Tooltip, Filler, Legend,
} from "chart.js";
import { Line } from "react-chartjs-2";
import client from "../../api/client";

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Filler, Legend);

export default function PortfolioHistoryChart({ convert = (v) => v, currency = "USD" }) {
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [view, setView] = useState("value"); // "value" | "pnl"

  useEffect(() => {
    client.get("/performance/history")
      .then((res) => setHistory(res.data.data ?? []))
      .catch(() => setHistory([]))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="card"><div className="state-center">Loading portfolio history…</div></div>;
  if (!history.length) return null;

  const labels = history.map((h) => h.date);

  const datasets =
    view === "value"
      ? [
          {
            label: "Market Value",
            data: history.map((h) => convert(h.total_value)),
            borderColor: "#2563EB",
            backgroundColor: "rgba(37,99,235,0.08)",
            borderWidth: 1.5, pointRadius: 0, fill: true, tension: 0.3,
          },
          {
            label: "Invested",
            data: history.map((h) => convert(h.total_invested)),
            borderColor: "#9CA3AF",
            backgroundColor: "transparent",
            borderWidth: 1.5, borderDash: [4, 4],
            pointRadius: 0, fill: false, tension: 0.3,
          },
        ]
      : [
          {
            label: "P&L",
            data: history.map((h) => convert(h.pnl_abs)),
            borderColor: history[history.length - 1]?.pnl_abs >= 0 ? "#16A34A" : "#DC2626",
            backgroundColor: history[history.length - 1]?.pnl_abs >= 0
              ? "rgba(22,163,74,0.08)" : "rgba(220,38,38,0.08)",
            borderWidth: 1.5, pointRadius: 0, fill: true, tension: 0.3,
          },
        ];

  const options = {
    responsive: true,
    plugins: {
      legend: {
        display: view === "value",
        position: "top",
        align: "end",
        labels: { font: { size: 11, family: "Inter" }, color: "#6B6B6B",
          usePointStyle: true, pointStyleWidth: 8, padding: 12 },
      },
      tooltip: {
        mode: "index", intersect: false,
        callbacks: {
          label: (ctx) => ` ${ctx.dataset.label}: ${currency} ${ctx.parsed.y.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`,
        },
      },
    },
    scales: {
      x: {
        grid: { display: false },
        ticks: { color: "#6B6B6B", font: { size: 11, family: "Inter" }, maxTicksLimit: 8, maxRotation: 0 },
      },
      y: {
        grid: { color: "#E5E5E5", lineWidth: 0.5 },
        border: { display: false },
        ticks: {
          color: "#6B6B6B", font: { size: 11, family: "Inter" },
          callback: (v) => `${currency} ${v.toLocaleString()}`,
        },
      },
    },
    interaction: { mode: "nearest", axis: "x", intersect: false },
  };

  return (
    <div className="card">
      <div className="chart-header">
        <p className="card-title" style={{ margin: 0 }}>Portfolio Evolution</p>
        <div style={{ display: "flex", gap: "4px" }}>
          {[{ val: "value", label: "Value" }, { val: "pnl", label: "P&L" }].map(({ val, label }) => (
            <button key={val} className={`period-btn ${view === val ? "active" : ""}`}
              onClick={() => setView(val)}>{label}</button>
          ))}
        </div>
      </div>
      <Line data={{ labels, datasets }} options={options} />
    </div>
  );
}

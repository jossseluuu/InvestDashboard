import { useState, useEffect } from "react";
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
  Filler,
  Legend,
} from "chart.js";
import { Line } from "react-chartjs-2";
import client from "../../api/client";

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Filler, Legend);

const PERIODS = ["1mo", "3mo", "6mo", "1y", "2y"];

const PALETTE = [
  "#2563EB", "#16A34A", "#D97706", "#9333EA",
  "#EF4444", "#0891B2", "#DB2777", "#65A30D",
];

function fmt(num) {
  return Number(num).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

// Merge multiple date-indexed series into a union of all dates
function mergeHistories(seriesMap) {
  const dateSet = new Set();
  Object.values(seriesMap).forEach((arr) => arr.forEach((h) => dateSet.add(h.date)));
  const dates = Array.from(dateSet).sort();
  return dates;
}

export default function PerformanceChart({ assets, currency = "USD", convert = (v) => v }) {
  const [ticker, setTicker] = useState("ALL");
  const [period, setPeriod] = useState("6mo");
  // Single ticker mode
  const [history, setHistory] = useState([]);
  const [purchasePoint, setPurchasePoint] = useState(null);
  // ALL mode
  const [allHistories, setAllHistories] = useState({}); // { AAPL: [...], MSFT: [...] }
  const [loading, setLoading] = useState(false);

  // When assets load, default to ALL if multiple assets
  useEffect(() => {
    if (assets.length === 0) return;
    // keep current selection valid
    if (ticker !== "ALL" && !assets.find((a) => a.ticker === ticker)) {
      setTicker("ALL");
    }
  }, [assets]); // eslint-disable-line react-hooks/exhaustive-deps

  // Fetch data when ticker or period changes
  useEffect(() => {
    if (assets.length === 0) return;

    if (ticker === "ALL") {
      setLoading(true);
      setHistory([]);
      setPurchasePoint(null);
      Promise.all(
        assets.map((a) =>
          client
            .get(`/prices/history/${a.ticker}?period=${period}`)
            .then((res) => ({ ticker: a.ticker, data: res.data.data?.history ?? [] }))
            .catch(() => ({ ticker: a.ticker, data: [] }))
        )
      ).then((results) => {
        const map = {};
        results.forEach(({ ticker: t, data }) => { map[t] = data; });
        setAllHistories(map);
        setLoading(false);
      });
    } else {
      setLoading(true);
      setAllHistories({});
      client
        .get(`/prices/history/${ticker}?period=${period}`)
        .then((res) => {
          setHistory(res.data.data?.history ?? []);
          setPurchasePoint(res.data.data?.purchase_point ?? null);
        })
        .catch(() => { setHistory([]); setPurchasePoint(null); })
        .finally(() => setLoading(false));
    }
  }, [ticker, period, assets.length]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Build chart data ──────────────────────────────────────────────────────

  let chartData, options;

  if (ticker === "ALL") {
    const tickers = Object.keys(allHistories);
    const labels = mergeHistories(allHistories);

    const datasets = tickers.map((t, i) => {
      const color = PALETTE[i % PALETTE.length];
      const dataMap = Object.fromEntries(allHistories[t].map((h) => [h.date, h.close]));
      return {
        label: t,
        data: labels.map((d) => {
          const v = dataMap[d];
          return v != null ? convert(v) : null;
        }),
        borderColor: color,
        backgroundColor: "transparent",
        borderWidth: 1.5,
        pointRadius: 0,
        pointHoverRadius: 4,
        fill: false,
        tension: 0.3,
        spanGaps: true,
      };
    });

    chartData = { labels, datasets };

    options = {
      responsive: true,
      maintainAspectRatio: true,
      plugins: {
        legend: {
          display: true,
          position: "top",
          align: "end",
          labels: { font: { size: 11, family: "Inter" }, usePointStyle: true, pointStyleWidth: 8, padding: 12 },
        },
        tooltip: {
          mode: "index",
          intersect: false,
          callbacks: {
            label: (ctx) => ` ${ctx.dataset.label}: ${currency} ${fmt(ctx.parsed.y)}`,
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { color: "#6B6B6B", font: { size: 11, family: "Inter" }, maxTicksLimit: 6, maxRotation: 0 },
        },
        y: {
          grid: { color: "rgba(0,0,0,0.05)", lineWidth: 0.5 },
          border: { display: false },
          ticks: {
            color: "#6B6B6B",
            font: { size: 11, family: "Inter" },
            callback: (v) => `${currency} ${v.toLocaleString()}`,
          },
        },
      },
      interaction: { mode: "nearest", axis: "x", intersect: false },
    };
  } else {
    const labels = history.map((h) => h.date);
    const closes = history.map((h) => convert(h.close));
    const isPositive = closes.length > 1 && closes[closes.length - 1] >= closes[0];
    const lineColor = isPositive ? "#16A34A" : "#DC2626";

    const purchaseDateIdx = purchasePoint ? labels.indexOf(purchasePoint.date) : -1;
    const pointRadii = labels.map((_, i) => (i === purchaseDateIdx ? 7 : 0));
    const pointColors = labels.map((_, i) => i === purchaseDateIdx ? "#2563EB" : lineColor);
    const pointBorderColors = labels.map((_, i) => i === purchaseDateIdx ? "#ffffff" : lineColor);

    chartData = {
      labels,
      datasets: [{
        data: closes,
        borderColor: lineColor,
        backgroundColor: `${lineColor}14`,
        borderWidth: 1.5,
        pointRadius: pointRadii,
        pointBackgroundColor: pointColors,
        pointBorderColor: pointBorderColors,
        pointBorderWidth: labels.map((_, i) => (i === purchaseDateIdx ? 2 : 0)),
        pointHoverRadius: labels.map((_, i) => (i === purchaseDateIdx ? 9 : 4)),
        fill: true,
        tension: 0.3,
      }],
    };

    options = {
      responsive: true,
      maintainAspectRatio: true,
      plugins: {
        legend: { display: false },
        tooltip: {
          mode: "index",
          intersect: false,
          callbacks: {
            label: (ctx) => {
              const base = ` Price: ${currency} ${fmt(ctx.parsed.y)}`;
              if (ctx.dataIndex === purchaseDateIdx && purchasePoint) {
                const cvtCost = convert(purchasePoint.avg_cost);
                const cvtPrice = convert(purchasePoint.price);
                return [
                  base,
                  ` ── Purchase day ──`,
                  ` Avg cost: ${currency} ${fmt(cvtCost)}`,
                  ` Units: ${purchasePoint.quantity}`,
                  ` Diff: ${cvtPrice >= cvtCost ? "+" : ""}${fmt(cvtPrice - cvtCost)}`,
                ];
              }
              return base;
            },
            labelTextColor: (ctx) => ctx.dataIndex === purchaseDateIdx ? "#2563EB" : "#111111",
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { color: "#6B6B6B", font: { size: 11, family: "Inter" }, maxTicksLimit: 6, maxRotation: 0 },
        },
        y: {
          grid: { color: "rgba(0,0,0,0.05)", lineWidth: 0.5 },
          border: { display: false },
          ticks: {
            color: "#6B6B6B",
            font: { size: 11, family: "Inter" },
            callback: (v) => `${currency} ${v.toLocaleString()}`,
          },
        },
      },
      interaction: { mode: "nearest", axis: "x", intersect: false },
    };
  }

  const isEmpty = ticker === "ALL"
    ? Object.keys(allHistories).length === 0 || Object.values(allHistories).every((a) => a.length === 0)
    : history.length === 0;

  return (
    <div className="card">
      <div className="chart-header">
        <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
          <div className="card-title" style={{ margin: 0 }}>Price History</div>
          {ticker !== "ALL" && purchasePoint && (
            <div style={{ display: "flex", alignItems: "center", gap: "5px", fontSize: "11px", color: "var(--color-text-muted)" }}>
              <span style={{
                display: "inline-block", width: "8px", height: "8px",
                borderRadius: "50%", background: "#2563EB", border: "2px solid #fff",
                boxShadow: "0 0 0 1.5px #2563EB",
              }} />
              Purchase on {purchasePoint.date}
            </div>
          )}
        </div>
        <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
          {assets.length > 0 && (
            <select
              className="input chart-ticker-select"
              value={ticker}
              onChange={(e) => { setTicker(e.target.value); setPurchasePoint(null); }}
            >
              <option value="ALL">All holdings</option>
              {assets.map((a) => (
                <option key={a.ticker} value={a.ticker}>{a.ticker}</option>
              ))}
            </select>
          )}
          <div className="period-selector">
            {PERIODS.map((p) => (
              <button
                key={p}
                className={`period-btn ${period === p ? "active" : ""}`}
                onClick={() => setPeriod(p)}
              >
                {p}
              </button>
            ))}
          </div>
        </div>
      </div>

      {loading ? (
        <div className="state-center">Loading chart data…</div>
      ) : isEmpty ? (
        <div className="state-center">No data available</div>
      ) : (
        <Line data={chartData} options={options} />
      )}
    </div>
  );
}

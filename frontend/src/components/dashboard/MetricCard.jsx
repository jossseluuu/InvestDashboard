function pnlClass(value) {
  if (value > 0) return "pnl-positive";
  if (value < 0) return "pnl-negative";
  return "pnl-neutral";
}

function pnlPrefix(value) {
  return value > 0 ? "+" : "";
}

export default function MetricCard({ title, value, sub, type = "default" }) {
  const valueClass =
    type === "pnl"
      ? pnlClass(typeof value === "number" ? value : parseFloat(value))
      : "";

  const displayValue =
    type === "pnl" && typeof value === "number"
      ? `${pnlPrefix(value)}${value.toLocaleString("en-US", {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
        })}`
      : value;

  return (
    <div className="card">
      <p className="card-title">{title}</p>
      <p className={`metric-value ${valueClass}`}>{displayValue}</p>
      {sub && <p className="metric-sub">{sub}</p>}
    </div>
  );
}

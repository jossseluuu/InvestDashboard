function fmt(num, decimals = 2) {
  if (num == null) return "—";
  return Number(num).toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function PnlCell({ value }) {
  if (value == null) return <td style={{ padding: "14px 12px" }}>—</td>;
  const cls = value > 0 ? "pnl-positive" : value < 0 ? "pnl-negative" : "pnl-neutral";
  const prefix = value > 0 ? "+" : "";
  return (
    <td className={cls} style={{ padding: "14px 12px" }}>
      {prefix}{fmt(value)}
    </td>
  );
}

function TypeBadge({ type }) {
  return <span className={`badge badge-${type}`}>{type.toUpperCase()}</span>;
}

export default function PortfolioTable({ assets, onDelete }) {
  if (!assets.length) {
    return (
      <div className="card">
        <p className="state-center">No assets yet. Add your first asset to get started.</p>
      </div>
    );
  }

  const totalValue = assets.reduce((sum, a) => sum + (a.current_value ?? a.avg_cost * a.quantity), 0);

  return (
    <div className="card" style={{ padding: 0, overflowX: "auto" }}>
      <table className="data-table">
        <thead>
          <tr>
            <th>Ticker</th>
            <th>Type</th>
            <th style={{ textAlign: "right" }}>Quantity</th>
            <th style={{ textAlign: "right" }}>Avg Cost</th>
            <th style={{ textAlign: "right" }}>Price</th>
            <th style={{ textAlign: "right" }}>Value</th>
            <th style={{ textAlign: "right" }}>P&amp;L</th>
            <th style={{ textAlign: "right" }}>P&amp;L %</th>
            <th style={{ textAlign: "right" }}>Weight</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {assets.map((a) => {
            const currentValue = a.current_value ?? a.avg_cost * a.quantity;
            const pnlAbs = a.pnl_abs ?? currentValue - a.avg_cost * a.quantity;
            const pnlPct = a.pnl_pct ?? (pnlAbs / (a.avg_cost * a.quantity)) * 100;
            const weight = totalValue > 0 ? (currentValue / totalValue) * 100 : 0;

            return (
              <tr key={a.id}>
                <td style={{ padding: "14px 12px" }}>
                  <span style={{ fontWeight: 500 }}>{a.ticker}</span>
                  <br />
                  <span style={{ fontSize: "12px", color: "var(--color-text-muted)" }}>{a.name}</span>
                </td>
                <td style={{ padding: "14px 12px" }}>
                  <TypeBadge type={a.asset_type} />
                </td>
                <td style={{ textAlign: "right", padding: "14px 12px" }}>{fmt(a.quantity, 4)}</td>
                <td style={{ textAlign: "right", padding: "14px 12px" }}>{fmt(a.avg_cost)}</td>
                <td style={{ textAlign: "right", padding: "14px 12px" }}>
                  {a.current_price != null ? fmt(a.current_price) : "—"}
                </td>
                <td style={{ textAlign: "right", padding: "14px 12px" }}>{fmt(currentValue)}</td>
                <PnlCell value={pnlAbs} />
                <td
                  style={{ textAlign: "right", padding: "14px 12px" }}
                  className={pnlPct > 0 ? "pnl-positive" : pnlPct < 0 ? "pnl-negative" : "pnl-neutral"}
                >
                  {pnlPct > 0 ? "+" : ""}{fmt(pnlPct, 2)}%
                </td>
                <td style={{ textAlign: "right", padding: "14px 12px", color: "var(--color-text-muted)" }}>
                  {fmt(a.weight ?? weight, 1)}%
                </td>
                <td style={{ padding: "14px 12px", textAlign: "right" }}>
                  <button
                    className="btn btn-danger btn-sm"
                    onClick={() => onDelete(a.id)}
                    aria-label={`Remove ${a.ticker}`}
                  >
                    Remove
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

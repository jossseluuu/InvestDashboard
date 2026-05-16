function fmt(num, decimals = 2) {
  if (num == null) return "—";
  return Number(num).toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export default function AssetRow({ asset, onDelete, onEdit }) {
  const currentValue = asset.current_value ?? asset.avg_cost * asset.quantity;
  const pnlAbs = asset.pnl_abs ?? currentValue - asset.avg_cost * asset.quantity;
  const pnlPct = asset.pnl_pct ?? (pnlAbs / (asset.avg_cost * asset.quantity)) * 100;
  const pnlClass = pnlAbs > 0 ? "pnl-positive" : pnlAbs < 0 ? "pnl-negative" : "pnl-neutral";

  return (
    <tr>
      <td style={{ padding: "14px 12px", fontWeight: 500 }}>{asset.ticker}</td>
      <td style={{ padding: "14px 12px", fontSize: "12px", color: "var(--color-text-muted)" }}>
        {asset.name}
        {asset.purchase_date && (
          <div style={{ fontSize: "11px", color: "var(--color-neutral)", marginTop: "2px" }}>
            Since {asset.purchase_date}
          </div>
        )}
      </td>
      <td style={{ padding: "14px 12px" }}>
        <span className={`badge badge-${asset.asset_type}`}>{asset.asset_type.toUpperCase()}</span>
      </td>
      <td style={{ padding: "14px 12px", textAlign: "right" }}>{fmt(asset.quantity, 4)}</td>
      <td style={{ padding: "14px 12px", textAlign: "right" }}>{fmt(asset.avg_cost)}</td>
      <td style={{ padding: "14px 12px", textAlign: "right" }}>
        {asset.current_price != null ? fmt(asset.current_price) : "—"}
      </td>
      <td style={{ padding: "14px 12px", textAlign: "right" }}>{fmt(currentValue)}</td>
      <td className={pnlClass} style={{ padding: "14px 12px", textAlign: "right" }}>
        {pnlAbs > 0 ? "+" : ""}{fmt(pnlAbs)}
      </td>
      <td className={pnlClass} style={{ padding: "14px 12px", textAlign: "right" }}>
        {pnlPct > 0 ? "+" : ""}{fmt(pnlPct)}%
      </td>
      <td style={{ padding: "14px 12px", textAlign: "right" }}>
        <div style={{ display: "flex", gap: "6px", justifyContent: "flex-end" }}>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => onEdit(asset)}
            aria-label={`Edit ${asset.ticker}`}
          >
            Edit
          </button>
          <button
            className="btn btn-danger btn-sm"
            onClick={() => onDelete(asset.id)}
            aria-label={`Remove ${asset.ticker}`}
          >
            Remove
          </button>
        </div>
      </td>
    </tr>
  );
}

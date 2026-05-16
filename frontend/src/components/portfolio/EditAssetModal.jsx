import { useState } from "react";

export default function EditAssetModal({ asset, onSave, onClose }) {
  const [form, setForm] = useState({
    quantity: String(asset.quantity),
    avg_cost: String(asset.avg_cost),
    purchase_date: asset.purchase_date ?? "",
    notes: asset.notes ?? "",
  });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  function handleChange(e) {
    setForm((prev) => ({ ...prev, [e.target.name]: e.target.value }));
    setError("");
  }

  async function handleSubmit(e) {
    e.preventDefault();
    const quantity = parseFloat(form.quantity);
    const avg_cost = parseFloat(form.avg_cost);

    if (isNaN(quantity) || quantity <= 0) return setError("Quantity must be greater than 0");
    if (isNaN(avg_cost) || avg_cost <= 0) return setError("Average cost must be greater than 0");

    setSaving(true);
    try {
      await onSave(asset.id, {
        quantity,
        avg_cost,
        purchase_date: form.purchase_date || null,
        notes: form.notes || null,
      });
      onClose();
    } catch (err) {
      setError(err.response?.data?.error ?? "Failed to update asset");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="modal-overlay" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal">
        <div style={{ marginBottom: "24px" }}>
          <p className="modal-title" style={{ marginBottom: "4px" }}>
            Edit {asset.ticker}
          </p>
          <p style={{ fontSize: "12px", color: "var(--color-text-muted)" }}>{asset.name}</p>
        </div>

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: "14px" }}>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px" }}>
            <div className="input-group">
              <label className="input-label" htmlFor="quantity">Quantity *</label>
              <input
                id="quantity" name="quantity" className="input"
                type="number" min="0.000001" step="any"
                value={form.quantity} onChange={handleChange} autoFocus
              />
            </div>
            <div className="input-group">
              <label className="input-label" htmlFor="avg_cost">Avg Cost *</label>
              <input
                id="avg_cost" name="avg_cost" className="input"
                type="number" min="0.000001" step="any"
                value={form.avg_cost} onChange={handleChange}
              />
            </div>
          </div>

          {/* Live preview of total invested */}
          {form.quantity && form.avg_cost && (
            <div style={{
              background: "var(--color-bg)", border: "1px solid var(--color-border)",
              borderRadius: "8px", padding: "10px 14px", fontSize: "13px",
              color: "var(--color-text-muted)", display: "flex", gap: "24px",
            }}>
              <span>Total invested: <strong style={{ color: "var(--color-text-primary)" }}>
                {((parseFloat(form.quantity) || 0) * (parseFloat(form.avg_cost) || 0)).toFixed(2)} {asset.currency}
              </strong></span>
            </div>
          )}

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px" }}>
            <div className="input-group">
              <label className="input-label" htmlFor="purchase_date">Purchase Date</label>
              <input
                id="purchase_date" name="purchase_date" className="input"
                type="date" value={form.purchase_date} onChange={handleChange}
                max={new Date().toISOString().split("T")[0]}
              />
            </div>
            <div className="input-group">
              <label className="input-label" htmlFor="notes">Notes</label>
              <input
                id="notes" name="notes" className="input"
                placeholder="Optional note" value={form.notes} onChange={handleChange}
              />
            </div>
          </div>

          {error && <p style={{ color: "var(--color-danger)", fontSize: "13px" }}>{error}</p>}

          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Saving…" : "Save Changes"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

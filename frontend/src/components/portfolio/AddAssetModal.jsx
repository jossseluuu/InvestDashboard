import { useState } from "react";

const INITIAL = {
  ticker: "",
  name: "",
  input_mode: "units",
  quantity: "",
  amount_invested: "",
  avg_cost: "",
  currency: "USD",
  asset_type: "stock",
  purchase_date: "",
  notes: "",
};

export default function AddAssetModal({ onAdd, onClose }) {
  const [form, setForm] = useState(INITIAL);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  function handleChange(e) {
    const { name, value } = e.target;
    setForm((prev) => ({ ...prev, [name]: value }));
    setError("");
  }

  async function handleSubmit(e) {
    e.preventDefault();
    const avg_cost = parseFloat(form.avg_cost);

    if (!form.ticker.trim()) return setError("Ticker is required");
    if (!form.name.trim()) return setError("Name is required");
    if (isNaN(avg_cost) || avg_cost <= 0) return setError("Average cost must be greater than 0");

    if (form.input_mode === "units") {
      const q = parseFloat(form.quantity);
      if (isNaN(q) || q <= 0) return setError("Quantity must be greater than 0");
    } else {
      const a = parseFloat(form.amount_invested);
      if (isNaN(a) || a <= 0) return setError("Amount invested must be greater than 0");
    }

    const payload = {
      ticker: form.ticker.trim().toUpperCase(),
      name: form.name.trim(),
      input_mode: form.input_mode,
      avg_cost,
      currency: form.currency,
      asset_type: form.asset_type,
      purchase_date: form.purchase_date || null,
      notes: form.notes || null,
    };

    if (form.input_mode === "units") {
      payload.quantity = parseFloat(form.quantity);
    } else {
      payload.amount_invested = parseFloat(form.amount_invested);
    }

    setSaving(true);
    try {
      await onAdd(payload);
      onClose();
    } catch (err) {
      setError(err.response?.data?.error ?? "Failed to add asset");
    } finally {
      setSaving(false);
    }
  }

  const isUnits = form.input_mode === "units";

  return (
    <div className="modal-overlay" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" style={{ maxWidth: "520px" }}>
        <p className="modal-title">Add Asset</p>

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: "14px" }}>

          {/* Ticker + Type */}
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px" }}>
            <div className="input-group">
              <label className="input-label" htmlFor="ticker">Ticker *</label>
              <input
                id="ticker" name="ticker" className="input"
                placeholder="e.g. AAPL" value={form.ticker}
                onChange={handleChange} autoFocus
                style={{ textTransform: "uppercase" }}
              />
            </div>
            <div className="input-group">
              <label className="input-label" htmlFor="asset_type">Type *</label>
              <select id="asset_type" name="asset_type" className="input"
                value={form.asset_type} onChange={handleChange}>
                <option value="stock">Stock</option>
                <option value="etf">ETF</option>
                <option value="crypto">Crypto</option>
              </select>
            </div>
          </div>

          {/* Name */}
          <div className="input-group">
            <label className="input-label" htmlFor="name">Name *</label>
            <input
              id="name" name="name" className="input"
              placeholder="e.g. Apple Inc." value={form.name}
              onChange={handleChange}
            />
          </div>

          {/* Input mode toggle */}
          <div className="input-group">
            <label className="input-label">I want to enter</label>
            <div style={{ display: "flex", gap: "0", borderRadius: "8px", border: "1px solid var(--color-border)", overflow: "hidden" }}>
              {[{ val: "units", label: "Number of units" }, { val: "amount", label: "Amount invested" }].map(({ val, label }) => (
                <button
                  key={val} type="button"
                  onClick={() => setForm((p) => ({ ...p, input_mode: val }))}
                  style={{
                    flex: 1, padding: "8px 12px", fontSize: "13px", fontWeight: 500,
                    border: "none", cursor: "pointer",
                    background: form.input_mode === val ? "var(--color-accent)" : "transparent",
                    color: form.input_mode === val ? "#fff" : "var(--color-text-muted)",
                    transition: "all 0.15s",
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {/* Quantity / Amount + Avg Cost + Currency */}
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: "12px" }}>
            {isUnits ? (
              <div className="input-group">
                <label className="input-label" htmlFor="quantity">Units *</label>
                <input
                  id="quantity" name="quantity" className="input"
                  type="number" min="0.000001" step="any" placeholder="0.00"
                  value={form.quantity} onChange={handleChange}
                />
              </div>
            ) : (
              <div className="input-group">
                <label className="input-label" htmlFor="amount_invested">Amount *</label>
                <input
                  id="amount_invested" name="amount_invested" className="input"
                  type="number" min="0.01" step="any" placeholder="0.00"
                  value={form.amount_invested} onChange={handleChange}
                />
              </div>
            )}

            <div className="input-group">
              <label className="input-label" htmlFor="avg_cost">
                {isUnits ? "Avg Cost *" : "Price per unit *"}
              </label>
              <input
                id="avg_cost" name="avg_cost" className="input"
                type="number" min="0.000001" step="any" placeholder="0.00"
                value={form.avg_cost} onChange={handleChange}
              />
            </div>

            <div className="input-group">
              <label className="input-label" htmlFor="currency">Currency</label>
              <select id="currency" name="currency" className="input"
                value={form.currency} onChange={handleChange}>
                <option value="USD">USD</option>
                <option value="EUR">EUR</option>
                <option value="GBP">GBP</option>
              </select>
            </div>
          </div>

          {/* Derived preview */}
          {form.avg_cost && (isUnits ? form.quantity : form.amount_invested) && (
            <div style={{
              background: "var(--color-bg)", border: "1px solid var(--color-border)",
              borderRadius: "8px", padding: "10px 14px", fontSize: "13px",
              color: "var(--color-text-muted)", display: "flex", gap: "24px"
            }}>
              {isUnits ? (
                <>
                  <span>Units: <strong style={{ color: "var(--color-text-primary)" }}>{parseFloat(form.quantity) || 0}</strong></span>
                  <span>Total: <strong style={{ color: "var(--color-text-primary)" }}>
                    {((parseFloat(form.quantity) || 0) * (parseFloat(form.avg_cost) || 0)).toFixed(2)} {form.currency}
                  </strong></span>
                </>
              ) : (
                <>
                  <span>Units: <strong style={{ color: "var(--color-text-primary)" }}>
                    {((parseFloat(form.amount_invested) || 0) / (parseFloat(form.avg_cost) || 1)).toFixed(6)}
                  </strong></span>
                  <span>Total: <strong style={{ color: "var(--color-text-primary)" }}>
                    {parseFloat(form.amount_invested) || 0} {form.currency}
                  </strong></span>
                </>
              )}
            </div>
          )}

          {/* Purchase date + Notes */}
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

          {error && (
            <p style={{ color: "var(--color-danger)", fontSize: "13px" }}>{error}</p>
          )}

          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Adding…" : "Add Asset"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

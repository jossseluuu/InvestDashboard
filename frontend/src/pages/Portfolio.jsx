import { useState } from "react";
import { usePortfolio } from "../hooks/usePortfolio";
import AssetRow from "../components/portfolio/AssetRow";
import AddAssetModal from "../components/portfolio/AddAssetModal";
import EditAssetModal from "../components/portfolio/EditAssetModal";
import client from "../api/client";

function downloadCSV(assets) {
  const headers = ["Ticker","Name","Type","Quantity","Avg Cost","Currency","Purchase Date","Notes"];
  const rows = assets.map((a) => [
    a.ticker, a.name, a.asset_type, a.quantity, a.avg_cost,
    a.currency, a.purchase_date ?? "", a.notes ?? "",
  ]);
  const csv = [headers, ...rows].map((r) => r.map((v) => `"${v}"`).join(",")).join("\n");
  const blob = new Blob([csv], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `portfolio_${new Date().toISOString().split("T")[0]}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

async function importCSV(file, addAsset) {
  const text = await file.text();
  const lines = text.trim().split("\n").slice(1); // skip header
  const errors = [];
  for (const line of lines) {
    const cols = line.split(",").map((c) => c.replace(/^"|"$/g, "").trim());
    const [ticker, name, asset_type, quantity, avg_cost, currency, purchase_date, notes] = cols;
    try {
      await addAsset({
        ticker, name, asset_type: asset_type || "stock",
        quantity: parseFloat(quantity), avg_cost: parseFloat(avg_cost),
        currency: currency || "USD",
        purchase_date: purchase_date || null,
        notes: notes || null,
        input_mode: "units",
      });
    } catch (err) {
      errors.push(`${ticker}: ${err.response?.data?.error ?? err.message}`);
    }
  }
  return errors;
}

export default function Portfolio() {
  const { assets, loading, error, addAsset, updateAsset, removeAsset } = usePortfolio();
  const [showAdd, setShowAdd] = useState(false);
  const [editAsset, setEditAsset] = useState(null);
  const [importError, setImportError] = useState([]);
  const [importing, setImporting] = useState(false);

  async function handleImport(e) {
    const file = e.target.files[0];
    if (!file) return;
    setImporting(true);
    setImportError([]);
    const errs = await importCSV(file, addAsset);
    setImportError(errs);
    setImporting(false);
    e.target.value = "";
  }

  return (
    <div className="page-body">
      <div className="page-header">
        <h2 className="page-title">Manage Portfolio</h2>
        <div style={{ display: "flex", gap: "8px" }}>
          {/* CSV export */}
          <button
            className="btn btn-secondary"
            onClick={() => downloadCSV(assets)}
            disabled={assets.length === 0}
            title="Export to CSV"
          >
            ↓ Export CSV
          </button>

          {/* CSV import */}
          <label className="btn btn-secondary" style={{ cursor: "pointer" }} title="Import from CSV">
            {importing ? "Importing…" : "↑ Import CSV"}
            <input
              type="file" accept=".csv" style={{ display: "none" }}
              onChange={handleImport} disabled={importing}
            />
          </label>

          <button className="btn btn-primary" onClick={() => setShowAdd(true)}>
            + Add Asset
          </button>
        </div>
      </div>

      {/* Import errors */}
      {importError.length > 0 && (
        <div className="card" style={{ marginBottom: "16px", borderColor: "var(--color-danger)" }}>
          <p style={{ fontSize: "13px", fontWeight: 500, color: "var(--color-danger)", marginBottom: "8px" }}>
            Some rows could not be imported:
          </p>
          {importError.map((e, i) => (
            <p key={i} style={{ fontSize: "12px", color: "var(--color-danger)" }}>{e}</p>
          ))}
        </div>
      )}

      {loading && <div className="state-center">Loading assets…</div>}
      {error && (
        <div className="card">
          <p style={{ color: "var(--color-danger)" }}>{error}</p>
        </div>
      )}

      {!loading && !error && (
        assets.length === 0 ? (
          <div className="card">
            <div className="state-center" style={{ flexDirection: "column", gap: "12px" }}>
              <p>Your portfolio is empty.</p>
              <button className="btn btn-primary" onClick={() => setShowAdd(true)}>
                + Add your first asset
              </button>
            </div>
          </div>
        ) : (
          <div className="card" style={{ padding: 0, overflowX: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Ticker</th>
                  <th>Name</th>
                  <th>Type</th>
                  <th style={{ textAlign: "right" }}>Quantity</th>
                  <th style={{ textAlign: "right" }}>Avg Cost</th>
                  <th style={{ textAlign: "right" }}>Price</th>
                  <th style={{ textAlign: "right" }}>Value</th>
                  <th style={{ textAlign: "right" }}>P&amp;L</th>
                  <th style={{ textAlign: "right" }}>P&amp;L %</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {assets.map((a) => (
                  <AssetRow
                    key={a.id} asset={a}
                    onDelete={removeAsset}
                    onEdit={(asset) => setEditAsset(asset)}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )
      )}

      {showAdd && (
        <AddAssetModal onAdd={addAsset} onClose={() => setShowAdd(false)} />
      )}

      {editAsset && (
        <EditAssetModal
          asset={editAsset}
          onSave={updateAsset}
          onClose={() => setEditAsset(null)}
        />
      )}
    </div>
  );
}

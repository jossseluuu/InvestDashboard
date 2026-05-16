import { useState, useEffect } from "react";
import { usePortfolio } from "../hooks/usePortfolio";
import client from "../api/client";

function timeAgo(unixTs) {
  const diff = Math.floor(Date.now() / 1000) - unixTs;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

function ArticleList({ articles, loading, error }) {
  if (loading) return <div className="state-center" style={{ padding: "24px" }}>Loading…</div>;
  if (error) return <p style={{ color: "var(--color-danger)", fontSize: "13px" }}>{error}</p>;
  if (!articles.length) return <p style={{ color: "var(--color-text-muted)", fontSize: "13px" }}>No recent news found.</p>;

  return (
    <div style={{ display: "flex", flexDirection: "column" }}>
      {articles.map((a, i) => (
        <a
          key={i}
          href={a.url}
          target="_blank"
          rel="noopener noreferrer"
          style={{
            display: "block",
            padding: "14px 0",
            borderBottom: i < articles.length - 1 ? "1px solid var(--color-border)" : "none",
            textDecoration: "none",
            color: "inherit",
          }}
        >
          <p style={{
            fontSize: "13px", fontWeight: 500, lineHeight: 1.4,
            color: "var(--color-text-primary)", marginBottom: "4px",
          }}>
            {a.headline}
          </p>
          <p style={{
            fontSize: "12px", color: "var(--color-text-muted)", lineHeight: 1.4,
            display: "-webkit-box", WebkitLineClamp: 2,
            WebkitBoxOrient: "vertical", overflow: "hidden", marginBottom: "4px",
          }}>
            {a.summary}
          </p>
          <p style={{ fontSize: "11px", color: "var(--color-neutral)" }}>
            {a.source} · {a.published_at ? timeAgo(a.published_at) : ""}
          </p>
        </a>
      ))}
    </div>
  );
}

function TickerNews({ ticker }) {
  const [articles, setArticles] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    client.get(`/market/news/${ticker}`)
      .then((res) => setArticles(res.data.data ?? []))
      .catch((err) => setError(err.response?.data?.error ?? "Failed to load news"))
      .finally(() => setLoading(false));
  }, [ticker]);

  return (
    <div className="card" style={{ marginBottom: "16px" }}>
      <p className="card-title" style={{ marginBottom: "4px" }}>{ticker}</p>
      <ArticleList articles={articles} loading={loading} error={error} />
    </div>
  );
}

export default function News() {
  const { assets, loading: portLoading } = usePortfolio();
  const [selectedTicker, setSelectedTicker] = useState("all");

  const tickers = assets.map((a) => a.ticker);

  const tickersToShow =
    selectedTicker === "all" ? tickers : tickers.filter((t) => t === selectedTicker);

  return (
    <div className="page-body">
      <div className="page-header" style={{ marginBottom: "20px" }}>
        <h2 style={{ fontSize: "16px", fontWeight: 600 }}>Market News</h2>
        {!portLoading && tickers.length > 0 && (
          <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
            <span style={{ fontSize: "12px", color: "var(--color-text-muted)" }}>Filter:</span>
            <select
              className="input chart-ticker-select"
              value={selectedTicker}
              onChange={(e) => setSelectedTicker(e.target.value)}
            >
              <option value="all">All holdings</option>
              {tickers.map((t) => (
                <option key={t} value={t}>{t}</option>
              ))}
            </select>
          </div>
        )}
      </div>

      {portLoading && <div className="state-center">Loading portfolio…</div>}

      {!portLoading && tickers.length === 0 && (
        <div className="card">
          <p style={{ color: "var(--color-text-muted)", fontSize: "13px" }}>
            Add assets to your portfolio to see news.
          </p>
        </div>
      )}

      {tickersToShow.map((ticker) => (
        <TickerNews key={ticker} ticker={ticker} />
      ))}
    </div>
  );
}

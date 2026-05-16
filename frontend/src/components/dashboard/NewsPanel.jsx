import { useState, useEffect } from "react";
import client from "../../api/client";

function timeAgo(unixTs) {
  if (!unixTs) return "";
  const diff = Math.floor(Date.now() / 1000) - unixTs;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

/**
 * NewsPanel
 * - Without `ticker` prop: shows general market news
 * - With `ticker` prop: shows company-specific news
 */
export default function NewsPanel({ ticker }) {
  const [articles, setArticles] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    setArticles([]);

    const url = ticker
      ? `/market/news/${ticker}`
      : "/market/news/general";

    client.get(url)
      .then((res) => setArticles(res.data.data ?? []))
      .catch((err) => setError(err.response?.data?.error ?? "Failed to load news"))
      .finally(() => setLoading(false));
  }, [ticker]);

  const title = ticker ? `News — ${ticker}` : "Market News";

  return (
    <div className="card">
      <p className="card-title">{title}</p>

      {loading && <div className="state-center" style={{ padding: "24px" }}>Loading news…</div>}
      {error && <p style={{ color: "var(--color-danger)", fontSize: "13px" }}>{error}</p>}

      {!loading && !error && articles.length === 0 && (
        <p style={{ color: "var(--color-text-muted)", fontSize: "13px" }}>No recent news found.</p>
      )}

      <div style={{ display: "flex", flexDirection: "column" }}>
        {articles.map((a, i) => (
          <a
            key={i}
            href={a.url}
            target="_blank"
            rel="noopener noreferrer"
            style={{
              display: "block",
              padding: "12px 0",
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
              {a.source} · {timeAgo(a.published_at)}
            </p>
          </a>
        ))}
      </div>
    </div>
  );
}

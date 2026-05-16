"""Finnhub service — company news and market sentiment."""

import requests
from datetime import date, timedelta
from config import Config


def _get(endpoint: str, params: dict) -> dict | list:
    """Execute a single Finnhub API call and return the parsed JSON."""
    if not Config.FINNHUB_KEY:
        raise RuntimeError("FINNHUB_KEY is not configured in .env")
    params["token"] = Config.FINNHUB_KEY
    resp = requests.get(
        f"https://finnhub.io/api/v1/{endpoint}",
        params=params,
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()


def get_news(ticker: str, days: int = 7) -> list[dict]:
    """
    Return recent company news for a ticker.

    Fetches articles from the last `days` days (default 7).
    Each article has: headline, summary, url, source, datetime (unix ts).
    """
    try:
        today = date.today()
        from_date = (today - timedelta(days=days)).isoformat()
        to_date = today.isoformat()

        articles = _get(
            "company-news",
            {"symbol": ticker.upper(), "from": from_date, "to": to_date},
        )
        if not isinstance(articles, list):
            return []

        return [
            {
                "headline": a.get("headline", ""),
                "summary": a.get("summary", ""),
                "url": a.get("url", ""),
                "source": a.get("source", ""),
                "published_at": a.get("datetime", 0),
                "image": a.get("image", ""),
            }
            for a in articles[:7]  # limit to 7 most recent
        ]
    except RuntimeError:
        raise
    except Exception as exc:
        raise ValueError(f"Failed to fetch news for '{ticker}': {exc}") from exc


def get_market_news(category: str = "general", days: int = 7) -> list[dict]:
    """
    Return general market news (not ticker-specific).
    Categories: general, forex, crypto, merger.
    """
    try:
        articles = _get("news", {"category": category, "minId": 0})
        if not isinstance(articles, list):
            return []

        return [
            {
                "headline": a.get("headline", ""),
                "summary": a.get("summary", ""),
                "url": a.get("url", ""),
                "source": a.get("source", ""),
                "published_at": a.get("datetime", 0),
            }
            for a in articles[:10]
        ]
    except RuntimeError:
        raise
    except Exception as exc:
        raise ValueError(f"Failed to fetch market news: {exc}") from exc


def get_quote(ticker: str) -> dict:
    """
    Return a real-time quote from Finnhub.

    Fields: current price (c), open (o), high (h), low (l),
    previous close (pc), change (d), change percent (dp).
    """
    try:
        data = _get("quote", {"symbol": ticker.upper()})
        if not data or data.get("c", 0) == 0:
            raise ValueError(f"No quote data for '{ticker}'")
        return {
            "ticker": ticker.upper(),
            "price": data.get("c"),
            "open": data.get("o"),
            "high": data.get("h"),
            "low": data.get("l"),
            "prev_close": data.get("pc"),
            "change": data.get("d"),
            "change_pct": data.get("dp"),
        }
    except RuntimeError:
        raise
    except Exception as exc:
        raise ValueError(f"Failed to fetch quote for '{ticker}': {exc}") from exc

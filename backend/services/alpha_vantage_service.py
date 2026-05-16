"""Fundamentals service — uses yFinance exclusively (no Alpha Vantage needed)."""

import logging
import yfinance as yf

log = logging.getLogger(__name__)


def _safe_info(ticker_obj) -> dict:
    """
    Safely fetch t.info without raising.
    yFinance occasionally raises KeyError('currency') or other internal errors
    when Yahoo Finance returns a malformed response.
    """
    try:
        raw = ticker_obj.info
        if isinstance(raw, dict) and len(raw) > 1:
            return raw
    except Exception as e:
        log.warning("t.info failed for ticker: %s", e)
    return {}


def _safe_fast(ticker_obj):
    """Return fast_info or None."""
    try:
        return ticker_obj.fast_info
    except Exception:
        return None


def get_fundamentals(ticker: str) -> dict:
    """
    Return key fundamental data for a ticker using yFinance.
    Falls back to fast_info when full info is unavailable.
    """
    try:
        t = yf.Ticker(ticker)
        info = _safe_info(t)
        fast = _safe_fast(t)

        def _i(key, default=None):
            val = info.get(key)
            return val if val not in (None, "N/A", "None", "", "nan") else default

        def _f(attr, default=None):
            if fast is None:
                return default
            try:
                val = getattr(fast, attr, None)
                return float(val) if val is not None else default
            except Exception:
                return default

        def _s(attr, default=None):
            """Get string attribute from fast_info safely."""
            if fast is None:
                return default
            try:
                val = getattr(fast, attr, None)
                return str(val) if val not in (None, "N/A", "None", "") else default
            except Exception:
                return default

        result = {
            "ticker": ticker.upper(),
            "name": _i("longName") or _i("shortName", ticker),
            "sector": _i("sector"),
            "industry": _i("industry"),
            "description": _i("longBusinessSummary"),
            "market_cap": _i("marketCap") or _f("market_cap"),
            "pe_ratio": _i("trailingPE"),
            "forward_pe": _i("forwardPE"),
            "eps": _i("trailingEps"),
            "dividend_yield": _i("dividendYield"),
            "beta": _i("beta"),
            "week_52_high": _i("fiftyTwoWeekHigh") or _f("fifty_two_week_high"),
            "week_52_low": _i("fiftyTwoWeekLow") or _f("fifty_two_week_low"),
            "avg_volume": _i("averageVolume") or _f("three_month_average_volume"),
            "volume": _i("volume") or _f("last_volume"),
            "exchange": _i("exchange"),
            "currency": _i("currency") or _s("currency") or "USD",
            "country": _i("country"),
            "website": _i("website"),
        }

        # If we got almost nothing from info, try to fill in basics from fast_info
        if not result["name"] or result["name"] == ticker:
            result["name"] = _s("quote_type") or ticker

        return result

    except Exception as exc:
        log.error("get_fundamentals(%s) failed: %s", ticker, exc)
        raise ValueError(f"Failed to fetch fundamentals for '{ticker}': {exc}") from exc


def get_market_overview() -> dict:
    """Return a snapshot of major market indices via yFinance."""
    indices = {
        "S&P 500": "^GSPC",
        "Nasdaq": "^IXIC",
        "Dow Jones": "^DJI",
        "Bitcoin": "BTC-USD",
        "Gold": "GC=F",
    }
    result = []
    for name, symbol in indices.items():
        try:
            fast = yf.Ticker(symbol).fast_info
            price = fast.last_price
            prev = fast.previous_close or price
            change_pct = ((price - prev) / prev * 100) if prev else 0.0
            result.append({
                "name": name,
                "ticker": symbol,
                "price": round(price, 2),
                "change_pct": round(change_pct, 4),
            })
        except Exception:
            pass

    return {"indices": result}

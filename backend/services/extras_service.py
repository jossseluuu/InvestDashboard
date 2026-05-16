"""
Extras service — dividends, earnings, analyst recommendations via yFinance 0.2.54+.

yFinance API reference for 0.2.54:
  t.dividends          → pd.Series (DatetimeIndex → float)
  t.earnings_dates     → pd.DataFrame with EPS estimates (replaces earnings_history in some versions)
  t.income_stmt        → annual income statement (has Net Income, etc.)
  t.recommendations    → pd.DataFrame with columns: period, strongBuy, buy, hold, sell, strongSell
  t.analyst_price_targets → dict with current, mean, high, low, numberOfAnalysts
  t.info               → full info dict (target prices, recommendation key, etc.)
"""

import logging
import yfinance as yf
import pandas as pd

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Dividends
# ---------------------------------------------------------------------------

def get_dividends(ticker: str) -> list[dict]:
    """Return the last 20 dividend payments, newest first."""
    try:
        t = yf.Ticker(ticker)
        divs = t.dividends
        if divs is None or (hasattr(divs, "empty") and divs.empty):
            return []

        result = []
        for date_idx, amount in divs.items():
            result.append({
                "date": date_idx.strftime("%Y-%m-%d"),
                "dividend": round(float(amount), 6),
            })
        return list(reversed(result))[:20]
    except Exception as exc:
        log.error("get_dividends(%s): %s", ticker, exc)
        raise ValueError(f"Failed to fetch dividends for '{ticker}': {exc}") from exc


# ---------------------------------------------------------------------------
# Earnings
# ---------------------------------------------------------------------------

def _parse_earnings_dates(t) -> list[dict]:
    """Try t.earnings_dates (yFinance 0.2.x) — returns future + past earnings."""
    try:
        df = t.earnings_dates
        if df is None or df.empty:
            return []
        rows = []
        for date_idx, row in df.iterrows():
            eps_est = row.get("EPS Estimate")
            eps_act = row.get("Reported EPS")
            surprise = row.get("Surprise(%)")
            rows.append({
                "date": date_idx.strftime("%Y-%m-%d") if hasattr(date_idx, "strftime") else str(date_idx)[:10],
                "eps_estimate": float(eps_est) if pd.notna(eps_est) else None,
                "eps_actual": float(eps_act) if pd.notna(eps_act) else None,
                "surprise_pct": float(surprise) if pd.notna(surprise) else None,
            })
        return rows
    except Exception as e:
        log.debug("earnings_dates failed: %s", e)
        return []


def _parse_earnings_history(t) -> list[dict]:
    """Fallback: t.earnings_history (older yFinance versions)."""
    try:
        df = t.earnings_history
        if df is None or df.empty:
            return []
        rows = []
        for _, row in df.head(8).iterrows():
            q = row.get("quarter") or row.get("Date") or ""
            rows.append({
                "date": str(q)[:10] if q else None,
                "eps_estimate": row.get("epsEstimate"),
                "eps_actual": row.get("epsActual"),
                "surprise_pct": row.get("epsDifference"),
            })
        return rows
    except Exception as e:
        log.debug("earnings_history failed: %s", e)
        return []


def get_earnings_calendar(ticker: str) -> dict:
    """Return earnings dates and EPS history."""
    try:
        t = yf.Ticker(ticker)

        # Next earnings date
        next_date = None
        try:
            cal = t.calendar
            if cal is not None:
                if isinstance(cal, dict):
                    dates = cal.get("Earnings Date", [])
                    if dates:
                        next_date = str(dates[0])[:10]
                elif hasattr(cal, "to_dict"):
                    cal_dict = cal.to_dict()
                    dates = list(cal_dict.get("Earnings Date", {}).values())
                    if dates:
                        next_date = str(dates[0])[:10]
        except Exception as e:
            log.debug("calendar failed: %s", e)

        # EPS history — try both APIs
        history = _parse_earnings_dates(t)
        if not history:
            history = _parse_earnings_history(t)

        # Keep only past earnings (those with actual EPS)
        past = [h for h in history if h.get("eps_actual") is not None]
        if not past:
            past = history[:8]

        return {
            "ticker": ticker.upper(),
            "next_earnings_date": next_date,
            "history": past[:8],
        }
    except Exception as exc:
        log.error("get_earnings_calendar(%s): %s", ticker, exc)
        raise ValueError(f"Failed to fetch earnings for '{ticker}': {exc}") from exc


# ---------------------------------------------------------------------------
# Analyst recommendations
# ---------------------------------------------------------------------------

def get_analyst_recommendations(ticker: str) -> dict:
    """Return analyst price targets and buy/sell/hold consensus."""
    try:
        t = yf.Ticker(ticker)

        # ── Price targets ──────────────────────────────────────────────────
        target_mean = target_high = target_low = current_price = None
        n_analysts = None
        rec_key = None
        mean_rating = None

        # Method 1: analyst_price_targets (0.2.54+)
        try:
            apt = t.analyst_price_targets
            if isinstance(apt, dict) and apt:
                target_mean = apt.get("mean")
                target_high = apt.get("high")
                target_low = apt.get("low")
                current_price = apt.get("current")
                n_analysts = apt.get("numberOfAnalysts")
                log.debug("analyst_price_targets: %s", apt)
        except Exception as e:
            log.debug("analyst_price_targets failed: %s", e)

        # Method 2: t.info fallback
        if target_mean is None:
            try:
                info = t.info or {}
                def _g(k):
                    v = info.get(k)
                    return v if v not in (None, "N/A", "None", "") else None
                target_mean = target_mean or _g("targetMeanPrice")
                target_high = target_high or _g("targetHighPrice")
                target_low = target_low or _g("targetLowPrice")
                current_price = current_price or _g("currentPrice") or _g("regularMarketPrice")
                n_analysts = n_analysts or _g("numberOfAnalystOpinions")
                rec_key = _g("recommendationKey")
                mean_rating = _g("recommendationMean")
            except Exception as e:
                log.debug("info fallback failed: %s", e)

        if current_price is None:
            try:
                current_price = t.fast_info.last_price
            except Exception:
                pass

        # ── Recommendation trend ───────────────────────────────────────────
        trend = []
        try:
            # recommendations_summary is the correct attribute in 0.2.54
            rec_df = None
            for attr in ("recommendations_summary", "recommendations"):
                try:
                    rec_df = getattr(t, attr)
                    if rec_df is not None and not rec_df.empty:
                        break
                except Exception:
                    pass

            if rec_df is not None and not rec_df.empty:
                # Normalize column names (vary by yFinance version)
                rec_df.columns = [c.strip() for c in rec_df.columns]
                for _, row in rec_df.head(4).iterrows():
                    def _int(k):
                        v = row.get(k, 0)
                        try:
                            return int(v) if pd.notna(v) else 0
                        except Exception:
                            return 0
                    period = str(row.get("period", row.get("Period", "")))
                    trend.append({
                        "period": period,
                        "strong_buy": _int("strongBuy"),
                        "buy": _int("buy"),
                        "hold": _int("hold"),
                        "sell": _int("sell"),
                        "strong_sell": _int("strongSell"),
                    })
        except Exception as e:
            log.debug("recommendations trend failed: %s", e)

        return {
            "ticker": ticker.upper(),
            "recommendation": rec_key,
            "mean_rating": mean_rating,
            "number_of_analysts": n_analysts,
            "target_price_mean": target_mean,
            "target_price_high": target_high,
            "target_price_low": target_low,
            "current_price": current_price,
            "trend": trend,
        }
    except Exception as exc:
        log.error("get_analyst_recommendations(%s): %s", ticker, exc)
        raise ValueError(f"Failed to fetch recommendations for '{ticker}': {exc}") from exc

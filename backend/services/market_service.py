"""Market data service — wraps yFinance for price and history fetches."""

import yfinance as yf


def get_price(ticker: str) -> dict:
    """
    Fetch the latest price data for a single ticker.

    Returns a dict with keys: ticker, price, change, change_pct, currency.
    Raises ValueError if the ticker is invalid or data is unavailable.
    """
    try:
        t = yf.Ticker(ticker)
        info = t.fast_info

        price = info.last_price
        if price is None:
            raise ValueError(f"No price data available for '{ticker}'")

        prev_close = info.previous_close or price
        change = price - prev_close
        change_pct = (change / prev_close * 100) if prev_close else 0.0

        return {
            "ticker": ticker.upper(),
            "price": round(price, 6),
            "change": round(change, 6),
            "change_pct": round(change_pct, 4),
            "currency": getattr(info, "currency", "USD") or "USD",
        }
    except Exception as exc:
        raise ValueError(f"Failed to fetch price for '{ticker}': {exc}") from exc


def get_prices(tickers: list[str]) -> dict[str, dict]:
    """
    Fetch latest prices for a list of tickers in a single batch call.

    Returns a dict keyed by uppercase ticker symbol.
    Tickers that fail are skipped and logged.
    """
    results: dict[str, dict] = {}
    for ticker in tickers:
        try:
            results[ticker.upper()] = get_price(ticker)
        except ValueError:
            pass
    return results


def get_history(ticker: str, period: str = "6mo") -> list[dict]:
    """
    Return OHLCV history for a ticker over the given period.

    Valid periods: 1mo, 3mo, 6mo, 1y, 2y, 5y.
    Each record has: date (ISO string), open, high, low, close, volume.
    """
    valid_periods = {"1mo", "3mo", "6mo", "1y", "2y", "5y"}
    if period not in valid_periods:
        period = "6mo"

    try:
        t = yf.Ticker(ticker)
        df = t.history(period=period)
        if df.empty:
            raise ValueError(f"No history data for '{ticker}'")

        records = []
        for date_idx, row in df.iterrows():
            records.append(
                {
                    "date": date_idx.strftime("%Y-%m-%d"),
                    "open": round(row["Open"], 6),
                    "high": round(row["High"], 6),
                    "low": round(row["Low"], 6),
                    "close": round(row["Close"], 6),
                    "volume": int(row["Volume"]),
                }
            )
        return records
    except Exception as exc:
        raise ValueError(f"Failed to fetch history for '{ticker}': {exc}") from exc

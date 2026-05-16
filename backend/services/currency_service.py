"""
Currency conversion service.

Primary:  SerpAPI Google Finance Markets (real-time, requires SERPAPI_KEY).
Fallback: yFinance forex pairs (USDEUR=X) when key is absent or call fails.

Cache TTL: 10 minutes per base currency.
"""

import time
import logging
import requests
import yfinance as yf
from config import Config

log = logging.getLogger(__name__)

_CACHE: dict[str, tuple[dict, float]] = {}
_TTL = 600  # 10 minutes

SUPPORTED = ["USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD"]


def _fresh(ts: float) -> bool:
    return (time.time() - ts) < _TTL


# ---------------------------------------------------------------------------
# SerpAPI — Google Finance Markets / currencies trend
# ---------------------------------------------------------------------------

def _serpapi_usd_rates() -> dict[str, float]:
    """
    Fetch all currency rates vs USD from SerpAPI Google Finance Markets.
    Returns dict: { "EUR": 0.886, "JPY": 144.5, "USD": 1.0, ... }
    where each value = units of that currency per 1 USD.
    """
    key = Config.SERPAPI_KEY
    if not key:
        raise RuntimeError("SERPAPI_KEY not set")

    resp = requests.get(
        "https://serpapi.com/search.json",
        params={"engine": "google_finance_markets", "trend": "currencies", "api_key": key},
        timeout=10,
    )
    resp.raise_for_status()
    body = resp.json()

    usd_rates: dict[str, float] = {"USD": 1.0}

    for trend in body.get("market_trends", []):
        if "currenc" not in trend.get("title", "").lower():
            continue
        for item in trend.get("results", []):
            symbol: str = item.get("stock", "")          # e.g. "EUR/USD" or "USD/JPY"
            price_raw = item.get("price")
            if price_raw is None or "/" not in symbol:
                continue
            try:
                price = float(str(price_raw).replace(",", "").strip())
            except ValueError:
                continue
            if price <= 0:
                continue

            left, right = [s.strip().upper() for s in symbol.split("/", 1)]

            # EUR/USD = 1.16  →  1 EUR = 1.16 USD  →  1 USD = 1/1.16 EUR = 0.862 EUR
            if right == "USD" and left in SUPPORTED:
                usd_rates[left] = round(1.0 / price, 6)

            # USD/JPY = 144.5  →  1 USD = 144.5 JPY
            elif left == "USD" and right in SUPPORTED:
                usd_rates[right] = round(price, 6)

    if len(usd_rates) <= 1:
        raise ValueError("SerpAPI returned no usable currency pairs")

    log.info("SerpAPI rates (base=USD): %s", usd_rates)
    return usd_rates


# ---------------------------------------------------------------------------
# yFinance fallback
# ---------------------------------------------------------------------------

def _yfinance_usd_rates() -> dict[str, float]:
    """Fetch rates from yFinance forex pairs as fallback."""
    rates: dict[str, float] = {"USD": 1.0}
    for target in SUPPORTED:
        if target == "USD":
            continue
        try:
            pair = f"USD{target}=X"
            price = yf.Ticker(pair).fast_info.last_price
            if price and price > 0:
                rates[target] = round(float(price), 6)
        except Exception:
            pass
    log.info("yFinance rates (base=USD): %s", rates)
    return rates


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _get_usd_rates() -> dict[str, float]:
    """Return USD-base rates, from cache or fresh fetch."""
    cached = _CACHE.get("USD")
    if cached and _fresh(cached[1]):
        return cached[0]

    try:
        rates = _serpapi_usd_rates()
    except Exception as e:
        log.warning("SerpAPI failed (%s), falling back to yFinance", e)
        try:
            rates = _yfinance_usd_rates()
        except Exception as e2:
            log.error("yFinance also failed: %s", e2)
            rates = {"USD": 1.0}

    _CACHE["USD"] = (rates, time.time())
    return rates


def get_all_rates(base: str = "USD") -> dict[str, float]:
    """
    Return live exchange rates expressed as: 1 unit of `base` = N units of target.
    E.g. get_all_rates("USD") → { "USD":1, "EUR":0.886, "JPY":144.5, ... }
    E.g. get_all_rates("EUR") → { "USD":1.16, "EUR":1, "JPY":163.2, ... }
    """
    base = base.upper()
    usd_rates = _get_usd_rates()   # always { "USD":1, "EUR":X, "JPY":Y, ... }

    if base == "USD":
        return usd_rates

    # Convert: rates relative to base currency
    base_per_usd = usd_rates.get(base)
    if not base_per_usd or base_per_usd == 0:
        log.warning("No rate for base=%s, returning USD rates", base)
        return usd_rates

    # 1 base = (1/base_per_usd) USD = (1/base_per_usd) * target_per_usd  target
    result: dict[str, float] = {}
    for cur, usd_val in usd_rates.items():
        result[cur] = round(usd_val / base_per_usd, 6)

    log.info("Rates (base=%s): %s", base, result)
    return result


def get_rate(from_currency: str, to_currency: str) -> float:
    """Return the rate: 1 unit of from_currency = N units of to_currency."""
    f, t = from_currency.upper(), to_currency.upper()
    if f == t:
        return 1.0
    rates = get_all_rates(f)
    rate = rates.get(t)
    if not rate:
        raise ValueError(f"No rate for {f}/{t}")
    return rate


def convert(amount: float, from_currency: str, to_currency: str) -> float:
    return round(amount * get_rate(from_currency, to_currency), 4)

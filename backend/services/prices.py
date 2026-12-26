"""Market prices with DB cache (A6).

* Quotes cached in `quotes` (TTL); failures return the last known price flagged ``stale``.
* Daily history cached in `price_history` as *actual traded closes*: Yahoo's split-adjusted
  closes are un-adjusted with the split calendar so they match historical quantities.
* Pence-quoted instruments (GBp/GBX, ZAc, ILA) are normalised to their major currency.
* Sources: yfinance (stocks/ETF/funds/crypto/futures), FT tearsheet scrape (funds by ISIN, quote only),
  CoinGecko (crypto quote fallback), metal spot via futures (per gram or troy ounce).
"""

from __future__ import annotations

import bisect
import logging
import re
import threading
from datetime import date, datetime, timedelta
from decimal import Decimal

import requests
from sqlalchemy import func, select

from config import Config
from db import SessionLocal, session_scope
from domain.money import D
from models import PriceHistory, Quote

log = logging.getLogger(__name__)
QUOTE_TTL = timedelta(minutes=15)
TROY_OUNCE_G = Decimal("31.1034768")
MINOR_UNITS = {"GBP_PENCE": ("GBP", 100), "GBX": ("GBP", 100), "ZAC": ("ZAR", 100), "ILA": ("ILS", 100)}
METALS = {"XAU": "GC=F", "XAG": "SI=F", "XPT": "PL=F", "XPD": "PA=F"}

_hist_cache: dict[str, tuple[list[date], list[Decimal], str]] = {}
_hist_lock = threading.Lock()


def normalise(price, currency: str | None) -> tuple[Decimal, str]:
    """Convert minor-unit quotes (pence) to major currency. Case matters: 'GBp' ≠ 'GBP'."""
    cur = currency or "USD"
    if cur == "GBp":
        return D(price) / 100, "GBP"
    up = cur.upper()
    if up in MINOR_UNITS and cur != "GBP":
        major, div = MINOR_UNITS[up]
        return D(price) / div, major
    return D(price), up


# ── Quotes ───────────────────────────────────────────────────────────────────

def _fetch_yf_quote(symbol: str) -> dict:
    import yfinance as yf
    t = yf.Ticker(symbol)
    fi = t.fast_info
    price = fi.last_price
    if price is None or price != price:  # NaN check
        raise ValueError(f"sin precio para {symbol}")
    p, ccy = normalise(price, getattr(fi, "currency", None))
    prev = fi.previous_close
    prev_d = normalise(prev, getattr(fi, "currency", None))[0] if prev else None
    return {"price": p, "prev_close": prev_d, "currency": ccy, "source": "yfinance"}


def _fetch_ft_quote(isin_ccy: str) -> dict:
    """FT tearsheet scrape: symbol like 'IE00B4L5Y983:EUR'."""
    url = f"https://markets.ft.com/data/funds/tearsheet/summary?s={isin_ccy}"
    r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0 (InvestDashboard)"})
    r.raise_for_status()
    m = re.search(r'mod-ui-data-list__value">([\d.,]+)<', r.text)
    if not m:
        raise ValueError("FT: precio no encontrado")
    ccy_m = re.search(r"Price \(([A-Z]{3})\)", r.text)
    ccy = ccy_m.group(1) if ccy_m else (isin_ccy.split(":")[1] if ":" in isin_ccy else "EUR")
    return {"price": D(m.group(1).replace(",", "")), "prev_close": None, "currency": ccy, "source": "ft"}


def _fetch_coingecko_quote(coin_id: str, vs: str = "eur") -> dict:
    r = requests.get("https://api.coingecko.com/api/v3/simple/price",
                     params={"ids": coin_id, "vs_currencies": vs, "include_24hr_change": "true"}, timeout=15)
    r.raise_for_status()
    data = r.json().get(coin_id) or {}
    if vs not in data:
        raise ValueError("CoinGecko: sin precio")
    price = D(str(data[vs]))
    chg = data.get(f"{vs}_24h_change")
    prev = price / (1 + D(str(chg)) / 100) if chg is not None else None
    return {"price": price, "prev_close": prev, "currency": vs.upper(), "source": "coingecko"}


def _fetch_quote(symbol: str, source: str) -> dict:
    if source == "ft":
        return _fetch_ft_quote(symbol)
    if source == "coingecko":
        return _fetch_coingecko_quote(symbol)
    if source == "metal":
        return _fetch_yf_quote(METALS.get(symbol.upper(), symbol))
    return _fetch_yf_quote(symbol)


def get_quote(symbol: str, source: str = "yfinance", max_age: timedelta = QUOTE_TTL) -> dict | None:
    """Cached quote. Returns dict(price, prev_close, currency, source, fetched_at, stale) or None."""
    key = f"{source}:{symbol}" if source not in ("yfinance",) else symbol
    s = SessionLocal
    q = s.get(Quote, key)
    now = datetime.utcnow()
    if q and now - q.fetched_at < max_age:
        return _quote_dict(q, stale=False)
    if Config.OFFLINE:
        return _quote_dict(q, stale=True) if q else None
    try:
        data = _fetch_quote(symbol, source)
    except Exception as exc:  # network/provider failure → last known value, flagged stale
        log.warning("quote %s (%s) failed: %s", symbol, source, exc)
        if q:
            return _quote_dict(q, stale=True)
        last = last_close(symbol)
        if last:
            return {"price": last[1], "prev_close": None, "currency": last[2], "source": "history",
                    "fetched_at": None, "stale": True, "as_of": last[0]}
        return None
    if q is None:
        q = Quote(symbol=key)
        s.add(q)
    q.price, q.prev_close, q.currency, q.source = data["price"], data["prev_close"], data["currency"], data["source"]
    q.fetched_at = now
    s.commit()
    return _quote_dict(q, stale=False)


def _quote_dict(q: Quote, stale: bool) -> dict:
    return {"price": q.price, "prev_close": q.prev_close, "currency": q.currency, "source": q.source,
            "fetched_at": q.fetched_at, "stale": stale}


def refresh_quotes(items: list[tuple[str, str]]) -> dict[str, dict | None]:
    out = {}
    for symbol, source in items:
        out[symbol] = get_quote(symbol, source)
    return out


# ── History ──────────────────────────────────────────────────────────────────

def _fetch_yf_history(symbol: str, start: date, end: date) -> tuple[list[tuple[date, Decimal]], str]:
    import yfinance as yf
    t = yf.Ticker(symbol)
    df = t.history(start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(), auto_adjust=False,
                   actions=True)
    if df.empty:
        return [], "USD"
    try:
        ccy = t.fast_info.currency
    except Exception:
        ccy = None
    try:
        splits = t.splits
        split_list = [(d.date(), float(r)) for d, r in splits.items() if r and r > 0]
    except Exception:
        split_list = []
    rows = []
    for idx, row in df.iterrows():
        d = idx.date()
        close = row.get("Close")
        if close is None or close != close:
            continue
        factor = 1.0
        for sd, ratio in split_list:
            if sd > d:
                factor *= ratio
        p, c = normalise(D(repr(float(close))) * D(repr(factor)), ccy)
        rows.append((d, p))
    return rows, normalise(1, ccy)[1]


def ensure_history(symbol: str, start: date, end: date | None = None, source: str = "yfinance") -> None:
    """Make sure price_history covers [start, end] for symbol (best effort)."""
    end = end or date.today()
    if Config.OFFLINE or source not in ("yfinance", "metal"):
        return
    yf_symbol = METALS.get(symbol.upper(), symbol) if source == "metal" else symbol
    with session_scope() as s:
        mn, mx = s.execute(select(func.min(PriceHistory.date), func.max(PriceHistory.date))
                           .where(PriceHistory.symbol == symbol)).one()
        ranges = []
        if mn is None:
            ranges.append((start, end))
        else:
            if start < mn - timedelta(days=4):
                ranges.append((start, mn))
            if mx < end - timedelta(days=1):
                ranges.append((mx - timedelta(days=5), end))
        for a, b in ranges:
            try:
                rows, ccy = _fetch_yf_history(yf_symbol, a, b)
            except Exception as exc:
                log.warning("history %s failed: %s", symbol, exc)
                continue
            existing = {d for (d,) in s.execute(select(PriceHistory.date).where(
                PriceHistory.symbol == symbol, PriceHistory.date >= a, PriceHistory.date <= b))}
            for d, p in rows:
                if d in existing:
                    s.query(PriceHistory).filter_by(symbol=symbol, date=d).update({"close": str(p)})
                else:
                    s.add(PriceHistory(symbol=symbol, date=d, close=p, currency=ccy, source="yfinance"))
    with _hist_lock:
        _hist_cache.pop(symbol, None)


def _load_hist(symbol: str) -> tuple[list[date], list[Decimal], str]:
    with _hist_lock:
        if symbol in _hist_cache:
            return _hist_cache[symbol]
    rows = SessionLocal.execute(select(PriceHistory.date, PriceHistory.close, PriceHistory.currency)
                                .where(PriceHistory.symbol == symbol).order_by(PriceHistory.date)).all()
    dates = [r[0] for r in rows]
    closes = [r[1] for r in rows]
    ccy = rows[-1][2] if rows else ""
    with _hist_lock:
        _hist_cache[symbol] = (dates, closes, ccy)
    return dates, closes, ccy


def invalidate_cache() -> None:
    with _hist_lock:
        _hist_cache.clear()


def price_on(symbol: str, on: date) -> tuple[Decimal, str, date] | None:
    """Last close on or before `on` → (price, currency, date)."""
    dates, closes, ccy = _load_hist(symbol)
    i = bisect.bisect_right(dates, on) - 1
    if i < 0:
        return None
    return closes[i], ccy, dates[i]


def last_close(symbol: str) -> tuple[date, Decimal, str] | None:
    dates, closes, ccy = _load_hist(symbol)
    return (dates[-1], closes[-1], ccy) if dates else None


def history_series(symbol: str, start: date, end: date | None = None) -> list[tuple[date, float]]:
    end = end or date.today()
    dates, closes, _ = _load_hist(symbol)
    return [(d, float(c)) for d, c in zip(dates, closes) if start <= d <= end]


def store_manual_history(symbol: str, rows: list[tuple[date, Decimal]], currency: str, source: str = "manual") -> None:
    with session_scope() as s:
        for d, p in rows:
            s.merge(PriceHistory(symbol=symbol, date=d, close=D(p), currency=currency, source=source))
    with _hist_lock:
        _hist_cache.pop(symbol, None)


# ── Search / metadata ────────────────────────────────────────────────────────

def search(query: str, limit: int = 10) -> list[dict]:
    """Ticker / ISIN / name search via Yahoo."""
    if Config.OFFLINE or not query.strip():
        return []
    import yfinance as yf
    try:
        res = yf.Search(query.strip(), max_results=limit, news_count=0)
        quotes = res.quotes or []
    except Exception as exc:
        log.warning("search failed: %s", exc)
        return []
    out = []
    for q in quotes:
        qt = (q.get("quoteType") or "").upper()
        kind = {"EQUITY": "stock", "ETF": "etf", "MUTUALFUND": "fund", "CRYPTOCURRENCY": "crypto",
                "FUTURE": "commodity", "INDEX": "index", "CURRENCY": "fx"}.get(qt, "stock")
        out.append({"symbol": q.get("symbol"), "name": q.get("longname") or q.get("shortname") or q.get("symbol"),
                    "exchange": q.get("exchDisp") or q.get("exchange"), "kind": kind, "quote_type": qt,
                    "sector": q.get("sectorDisp") or q.get("sector"), "industry": q.get("industryDisp")})
    return out


def metadata(symbol: str) -> dict:
    """Best-effort instrument metadata (country, sector, currency, name, ISIN)."""
    if Config.OFFLINE:
        return {}
    import yfinance as yf
    try:
        info = yf.Ticker(symbol).info or {}
    except Exception:
        return {}
    country_map = {"United States": "US", "Spain": "ES", "Germany": "DE", "France": "FR", "United Kingdom": "GB",
                   "Netherlands": "NL", "Ireland": "IE", "Switzerland": "CH", "Italy": "IT", "Japan": "JP",
                   "Canada": "CA", "China": "CN", "Taiwan": "TW", "Denmark": "DK", "Sweden": "SE",
                   "Luxembourg": "LU", "Belgium": "BE", "Portugal": "PT", "Australia": "AU", "Korea": "KR"}
    price_ccy = normalise(1, info.get("currency"))[1] if info.get("currency") else None
    return {"name": info.get("longName") or info.get("shortName"), "currency": price_ccy,
            "country": country_map.get(info.get("country", ""), None), "sector": info.get("sector"),
            "industry": info.get("industry"), "quote_type": info.get("quoteType"),
            "expense_ratio": info.get("netExpenseRatio") or info.get("annualReportExpenseRatio"),
            "category": info.get("category"), "isin": None}

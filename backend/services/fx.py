"""Historical FX from the European Central Bank reference rates (A3).

* Full history: https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip (CSV, units per 1 EUR)
* Stored in table fx_rates; in-memory index per currency for fast lookups.
* ``eur_per(ccy, d)`` returns EUR per 1 unit of `ccy` using the last rate on or before `d`.
"""

from __future__ import annotations

import bisect
import csv
import io
import logging
import threading
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal

import requests
from sqlalchemy import func, select

from config import Config
from db import SessionLocal, session_scope
from domain.money import D, ONE
from models import FxRate

log = logging.getLogger(__name__)
ECB_HIST = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
ECB_90D = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.zip"

# Approximate fallbacks used only when no ECB data is available (offline/tests). Reported via status().
FALLBACK_PER_EUR = {"USD": "1.08", "GBP": "0.85", "CHF": "0.95", "JPY": "160", "CAD": "1.47", "AUD": "1.63",
                    "SEK": "11.4", "NOK": "11.6", "DKK": "7.46", "PLN": "4.3", "CZK": "25", "HUF": "390",
                    "MXN": "18.5", "BRL": "5.5", "CNY": "7.8", "HKD": "8.4", "SGD": "1.45", "INR": "90"}

_lock = threading.Lock()
_index: dict[str, tuple[list[date], list[Decimal]]] = {}
_loaded = False
_used_fallback: set[str] = set()


def _parse_ecb_csv(text: str) -> list[tuple[date, str, Decimal]]:
    rows = []
    reader = csv.reader(io.StringIO(text))
    header = [h.strip() for h in next(reader)]
    for line in reader:
        if not line or not line[0].strip():
            continue
        d = datetime.strptime(line[0].strip(), "%Y-%m-%d").date()
        for ccy, raw in zip(header[1:], line[1:]):
            raw = raw.strip()
            if ccy and raw and raw != "N/A":
                rows.append((d, ccy, D(raw)))
    return rows


def sync_ecb(full: bool | None = None) -> int:
    """Download ECB rates and upsert. Full history on first run, last 90 days afterwards."""
    if Config.OFFLINE:
        return 0
    with session_scope() as s:
        latest = s.execute(select(func.max(FxRate.date))).scalar()
        if full is None:
            full = latest is None or (date.today() - latest).days > 80
        resp = requests.get(ECB_HIST if full else ECB_90D, timeout=60)
        resp.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            text = zf.read(zf.namelist()[0]).decode("utf-8")
        rows = _parse_ecb_csv(text)
        cutoff = (latest - timedelta(days=7)) if latest else None
        if cutoff:
            rows = [r for r in rows if r[0] > cutoff]
            existing = {(r.date, r.currency) for r in s.execute(
                select(FxRate).where(FxRate.date > cutoff)).scalars()}
        else:
            existing = set()
        n = 0
        for d, ccy, v in rows:
            if (d, ccy) in existing:
                continue
            s.add(FxRate(date=d, currency=ccy, per_eur=v))
            n += 1
    reload_index()
    log.info("ECB FX sync: %d new rows", n)
    return n


def reload_index() -> None:
    global _loaded
    with _lock:
        _index.clear()
        rows = SessionLocal.execute(select(FxRate.currency, FxRate.date, FxRate.per_eur)
                                    .order_by(FxRate.currency, FxRate.date)).all()
        for ccy, d, v in rows:
            dates, vals = _index.setdefault(ccy, ([], []))
            dates.append(d)
            vals.append(v)
        _loaded = True


def ensure_loaded() -> None:
    if not _loaded:
        reload_index()


def per_eur(ccy: str, on: date) -> Decimal:
    """Units of `ccy` per 1 EUR on or before `on`."""
    ccy = ccy.upper()
    if ccy == "EUR":
        return ONE
    ensure_loaded()
    series = _index.get(ccy)
    if series:
        dates, vals = series
        i = bisect.bisect_right(dates, on) - 1
        return vals[i] if i >= 0 else vals[0]
    if ccy in FALLBACK_PER_EUR:
        _used_fallback.add(ccy)
        return D(FALLBACK_PER_EUR[ccy])
    raise ValueError(f"Divisa sin tipo de cambio disponible: {ccy}")


def eur_per(ccy: str, on: date) -> Decimal:
    """EUR per 1 unit of `ccy` (the FxFn used by the engines)."""
    return ONE / per_eur(ccy, on)


def convert(amount, frm: str, to: str, on: date | None = None) -> Decimal:
    on = on or date.today()
    a = D(amount)
    if frm == to:
        return a
    return a * eur_per(frm, on) * per_eur(to, on)


def rates_table(base: str = "EUR", on: date | None = None) -> dict[str, float]:
    """1 `base` = N target, for the UI currency selector."""
    on = on or date.today()
    ensure_loaded()
    out = {}
    for c in sorted(set(_index) | {"EUR"} | set(FALLBACK_PER_EUR)):
        try:
            out[c] = float(convert(1, base, c, on))
        except ValueError:
            continue
    return out


def status() -> dict:
    ensure_loaded()
    last = max((v[0][-1] for v in _index.values() if v[0]), default=None)
    return {"currencies": sorted(_index), "last_date": last, "fallback_used": sorted(_used_fallback),
            "source": "ECB euro foreign exchange reference rates"}

"""Macro reference series (cached in macro_series): HICP Spain (Eurostat), ECB deposit facility rate,
Euribor 12M (ECB). Used for real returns (C8), risk-free rate (Sharpe) and the rate comparator (K3)."""

from __future__ import annotations

import bisect
import csv
import io
import logging
from datetime import date, datetime

import requests
from sqlalchemy import func, select

from config import Config
from db import SessionLocal, session_scope
from domain.money import D
from models import MacroSeries

log = logging.getLogger(__name__)

SERIES = {
    "hicp_es": {"label": "IPCA España (índice 2015=100)", "source": "Eurostat prc_hicp_midx",
                "url": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_midx"},
    "ecb_dfr": {"label": "BCE — facilidad de depósito (%)", "source": "ECB Data Portal FM.D.U2.EUR.4F.KR.DFR.LEV",
                "url": "https://data-api.ecb.europa.eu/service/data/FM/D.U2.EUR.4F.KR.DFR.LEV"},
    "euribor_12m": {"label": "Euríbor 12 meses (%)", "source": "ECB Data Portal FM.M.U2.EUR.RT.MM.EURIBOR1YD_.HSTA",
                    "url": "https://data-api.ecb.europa.eu/service/data/FM/M.U2.EUR.RT.MM.EURIBOR1YD_.HSTA"},
}


def _store(series: str, rows: list[tuple[date, float]], source: str) -> int:
    with session_scope() as s:
        existing = {d for (d,) in s.execute(select(MacroSeries.date).where(MacroSeries.series == series))}
        n = 0
        for d, v in rows:
            if d in existing:
                continue
            s.add(MacroSeries(series=series, date=d, value=D(v), source=source))
            n += 1
    return n


def sync_hicp() -> int:
    r = requests.get(SERIES["hicp_es"]["url"], params={"format": "JSON", "geo": "ES", "coicop": "CP00",
                                                       "unit": "I15", "sinceTimePeriod": "2000-01"}, timeout=40)
    r.raise_for_status()
    j = r.json()
    idx = j["dimension"]["time"]["category"]["index"]
    vals = j["value"]
    rows = []
    for period, pos in idx.items():
        v = vals.get(str(pos))
        if v is None:
            continue
        y, m = period.replace("M", "-").split("-")[:2]
        rows.append((date(int(y), int(m), 1), float(v)))
    return _store("hicp_es", rows, SERIES["hicp_es"]["source"])


def _sync_ecb_csv(series: str, last_n: int | None = None) -> int:
    params = {"format": "csvdata"}
    if last_n:
        params["lastNObservations"] = str(last_n)
    r = requests.get(SERIES[series]["url"], params=params, timeout=40)
    r.raise_for_status()
    rows = []
    for rec in csv.DictReader(io.StringIO(r.text)):
        tp, ov = rec.get("TIME_PERIOD"), rec.get("OBS_VALUE")
        if not tp or not ov:
            continue
        d = datetime.strptime(tp, "%Y-%m-%d").date() if len(tp) == 10 else datetime.strptime(tp + "-01", "%Y-%m-%d").date()
        rows.append((d, float(ov)))
    return _store(series, rows, SERIES[series]["source"])


def sync_all() -> dict:
    if Config.OFFLINE:
        return {}
    out = {}
    for name, fn in (("hicp_es", sync_hicp), ("ecb_dfr", lambda: _sync_ecb_csv("ecb_dfr", 400)),
                     ("euribor_12m", lambda: _sync_ecb_csv("euribor_12m", 240))):
        try:
            out[name] = fn()
        except Exception as exc:  # best effort: providers can be slow
            log.warning("macro %s failed: %s", name, exc)
            out[name] = f"error: {exc}"
    return out


def series(name: str) -> list[tuple[date, float]]:
    rows = SessionLocal.execute(select(MacroSeries.date, MacroSeries.value).where(MacroSeries.series == name)
                                .order_by(MacroSeries.date)).all()
    return [(d, float(v)) for d, v in rows]


def latest(name: str) -> dict | None:
    rows = series(name)
    if not rows:
        return None
    d, v = rows[-1]
    return {"series": name, "date": d.isoformat(), "value": v, **{k: SERIES[name][k] for k in ("label", "source")}}


def inflation_yoy() -> float | None:
    rows = series("hicp_es")
    if len(rows) < 13:
        return None
    return (rows[-1][1] / rows[-13][1] - 1) * 100


def cpi_deflator(on: date, base_date: date) -> float | None:
    """Ratio CPI(on)/CPI(base_date) (monthly index, last available month)."""
    rows = series("hicp_es")
    if not rows:
        return None
    ds = [d for d, _ in rows]

    def at(d: date) -> float:
        i = bisect.bisect_right(ds, d) - 1
        return rows[max(i, 0)][1]

    return at(on) / at(base_date)


def last_sync() -> dict:
    out = {}
    for name in SERIES:
        mx = SessionLocal.execute(select(func.max(MacroSeries.date)).where(MacroSeries.series == name)).scalar()
        out[name] = mx.isoformat() if mx else None
    return out

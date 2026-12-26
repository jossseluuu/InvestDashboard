"""Return metrics (pure): XIRR (money-weighted), TWR (time-weighted), period returns.

Rates are computed in float (they are ratios, not money) and returned as percentages.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Iterable

PERIODS = ("1D", "1W", "1M", "3M", "6M", "YTD", "1Y", "3Y", "5Y", "MAX")


def xirr(flows: Iterable[tuple[date, float | Decimal]], guess: float = 0.1) -> float | None:
    """Annualised money-weighted return (%) for investor cash flows.
    Convention: money invested is negative, money received (and final value) is positive."""
    cf = sorted(((d, float(a)) for d, a in flows if float(a) != 0.0), key=lambda x: x[0])
    if len(cf) < 2 or not (any(a < 0 for _, a in cf) and any(a > 0 for _, a in cf)):
        return None
    d0 = cf[0][0]
    ts = [((d - d0).days / 365.0, a) for d, a in cf]

    def npv(r: float) -> float:
        return sum(a / (1 + r) ** t for t, a in ts)

    def dnpv(r: float) -> float:
        return sum(-t * a / (1 + r) ** (t + 1) for t, a in ts)

    r = guess
    for _ in range(100):
        try:
            v, dv = npv(r), dnpv(r)
        except (OverflowError, ZeroDivisionError):
            break
        if dv == 0:
            break
        nr = r - v / dv
        if nr <= -0.999999:
            break
        if abs(nr - r) < 1e-10:
            return nr * 100
        r = nr
    # bisection fallback
    lo, hi = -0.9999, 10.0
    try:
        f_lo, f_hi = npv(lo), npv(hi)
    except OverflowError:
        return None
    if f_lo * f_hi > 0:
        return None
    for _ in range(300):
        mid = (lo + hi) / 2
        f_mid = npv(mid)
        if abs(f_mid) < 1e-8:
            break
        if f_lo * f_mid < 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2 * 100


def twr_index(values: list[tuple[date, float]], flows: dict[date, float]) -> list[tuple[date, float]]:
    """Chain-linked TWR index (starts at 100). Flows are assumed at the *start* of their day:
    r_t = V_t / (V_{t-1} + F_t) - 1. Days where the denominator is ≤ 0 are treated as 0 % return."""
    if not values:
        return []
    values = sorted(values)
    idx = 100.0
    out = [(values[0][0], idx)]
    for (d_prev, v_prev), (d, v) in zip(values, values[1:]):
        base = v_prev + flows.get(d, 0.0)
        r = (v / base - 1.0) if base > 0 else 0.0
        idx *= (1 + r)
        out.append((d, idx))
    return out


def daily_returns(index: list[tuple[date, float]]) -> list[float]:
    return [(b / a - 1.0) for (_, a), (_, b) in zip(index, index[1:]) if a]


def period_start(period: str, end: date, first: date) -> date:
    return {
        "1D": end - timedelta(days=1), "1W": end - timedelta(weeks=1), "1M": end - timedelta(days=30),
        "3M": end - timedelta(days=91), "6M": end - timedelta(days=182), "YTD": date(end.year, 1, 1) - timedelta(days=1),
        "1Y": end - timedelta(days=365), "3Y": end - timedelta(days=365 * 3), "5Y": end - timedelta(days=365 * 5),
    }.get(period, first)


def value_at(series: list[tuple[date, float]], d: date) -> float | None:
    """Last value on or before d (series sorted)."""
    found = None
    for sd, v in series:
        if sd <= d:
            found = v
        else:
            break
    return found


def period_returns(index: list[tuple[date, float]]) -> dict[str, dict]:
    """Cumulative and annualised TWR per standard period from a TWR index."""
    if len(index) < 2:
        return {p: {"return_pct": None, "annualized_pct": None} for p in PERIODS}
    first, end = index[0][0], index[-1][0]
    end_v = index[-1][1]
    out = {}
    for p in PERIODS:
        start = period_start(p, end, first)
        if start < first:
            out[p] = {"return_pct": None, "annualized_pct": None}
            continue
        start_v = value_at(index, start) or index[0][1]
        ret = end_v / start_v - 1.0 if start_v else None
        days = (end - max(start, first)).days
        ann = ((1 + ret) ** (365.0 / days) - 1.0) if (ret is not None and days >= 365) else None
        out[p] = {"return_pct": ret * 100 if ret is not None else None,
                  "annualized_pct": ann * 100 if ann is not None else None}
    return out


def calendar_returns(index: list[tuple[date, float]]) -> dict[int, float]:
    """TWR per calendar year (%)."""
    out: dict[int, float] = {}
    if len(index) < 2:
        return out
    years = sorted({d.year for d, _ in index})
    for y in years:
        start_v = value_at(index, date(y - 1, 12, 31)) or index[0][1]
        end_v = value_at(index, date(y, 12, 31))
        if start_v and end_v:
            out[y] = (end_v / start_v - 1.0) * 100
    return out


def monthly_returns(index: list[tuple[date, float]]) -> dict[str, float]:
    """TWR per month 'YYYY-MM' (%) — used for the heatmap."""
    out: dict[str, float] = {}
    if len(index) < 2:
        return out
    months = sorted({(d.year, d.month) for d, _ in index})
    for y, m in months:
        prev_end = date(y, m, 1) - timedelta(days=1)
        nm = date(y + (m == 12), (m % 12) + 1, 1) - timedelta(days=1)
        start_v = value_at(index, prev_end) or index[0][1]
        end_v = value_at(index, nm)
        if start_v and end_v:
            out[f"{y}-{m:02d}"] = (end_v / start_v - 1.0) * 100
    return out

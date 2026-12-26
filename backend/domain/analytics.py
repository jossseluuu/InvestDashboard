"""Risk and planning analytics (pure): volatility, drawdown, Sharpe/Sortino, correlations,
compound projections, FIRE, Monte Carlo, rebalancing, emergency fund."""

from __future__ import annotations

import math
from datetime import date
from typing import Iterable

import numpy as np

TRADING_DAYS = 252


# ── Risk ─────────────────────────────────────────────────────────────────────

def volatility(returns: list[float]) -> float | None:
    if len(returns) < 2:
        return None
    return float(np.std(returns, ddof=1) * math.sqrt(TRADING_DAYS) * 100)


def max_drawdown(index: list[tuple[date, float]]) -> dict:
    peak_v, peak_d, mdd, mdd_peak, mdd_trough = None, None, 0.0, None, None
    for d, v in index:
        if peak_v is None or v > peak_v:
            peak_v, peak_d = v, d
        dd = v / peak_v - 1.0 if peak_v else 0.0
        if dd < mdd:
            mdd, mdd_peak, mdd_trough = dd, peak_d, d
    current = (index[-1][1] / peak_v - 1.0) if index and peak_v else 0.0
    return {"max_drawdown_pct": mdd * 100, "peak_date": mdd_peak, "trough_date": mdd_trough,
            "current_drawdown_pct": current * 100}


def sharpe(returns: list[float], rf_annual_pct: float = 0.0) -> float | None:
    if len(returns) < 20:
        return None
    rf_d = (1 + rf_annual_pct / 100) ** (1 / TRADING_DAYS) - 1
    ex = np.array(returns) - rf_d
    sd = ex.std(ddof=1)
    return float(ex.mean() / sd * math.sqrt(TRADING_DAYS)) if sd > 0 else None


def sortino(returns: list[float], rf_annual_pct: float = 0.0) -> float | None:
    if len(returns) < 20:
        return None
    rf_d = (1 + rf_annual_pct / 100) ** (1 / TRADING_DAYS) - 1
    ex = np.array(returns) - rf_d
    downside = ex[ex < 0]
    if len(downside) < 10:
        return None   # too few losing days for a meaningful downside deviation (e.g. mostly manual valuations)
    dd = math.sqrt((np.minimum(ex, 0) ** 2).mean())   # target downside deviation over all observations
    return float(ex.mean() / dd * math.sqrt(TRADING_DAYS)) if dd > 0 else None


def correlation_matrix(series: dict[str, list[tuple[date, float]]]) -> dict:
    """Pearson correlation of daily returns on common dates. series: key -> [(date, price)]."""
    keys = [k for k, v in series.items() if len(v) > 20]
    if len(keys) < 2:
        return {"keys": keys, "matrix": []}
    common = set.intersection(*(set(d for d, _ in series[k]) for k in keys))
    dates = sorted(common)
    if len(dates) < 20:
        return {"keys": keys, "matrix": []}
    mat = []
    for k in keys:
        m = dict(series[k])
        prices = np.array([m[d] for d in dates], dtype=float)
        mat.append(np.diff(prices) / prices[:-1])
    corr = np.corrcoef(np.vstack(mat))
    return {"keys": keys, "matrix": [[round(float(x), 3) for x in row] for row in corr]}


# ── Planning ─────────────────────────────────────────────────────────────────

def compound_projection(current: float, monthly: float, annual_return_pct: float, years: int,
                        inflation_pct: float = 0.0, contribution_growth_pct: float = 0.0) -> list[dict]:
    r_m = (1 + annual_return_pct / 100) ** (1 / 12) - 1
    v, contributed, m_contrib = current, current, monthly
    rows = [{"year": 0, "value": v, "contributed": contributed, "real_value": v}]
    for y in range(1, years + 1):
        for _ in range(12):
            v = v * (1 + r_m) + m_contrib
            contributed += m_contrib
        m_contrib *= (1 + contribution_growth_pct / 100)
        real = v / (1 + inflation_pct / 100) ** y
        rows.append({"year": y, "value": v, "contributed": contributed, "real_value": real,
                     "gains": v - contributed})
    return rows


def fire_plan(annual_expenses: float, current: float, monthly_saving: float, annual_return_pct: float,
              swr_pct: float = 4.0, inflation_pct: float = 2.0, max_years: int = 80) -> dict:
    """FIRE: FI number = expenses / SWR. Years to reach it using real returns."""
    target = annual_expenses / (swr_pct / 100) if swr_pct > 0 else float("inf")
    real_r = (1 + annual_return_pct / 100) / (1 + inflation_pct / 100) - 1
    r_m = (1 + real_r) ** (1 / 12) - 1
    v, months = current, 0
    while v < target and months < max_years * 12:
        v = v * (1 + r_m) + monthly_saving
        months += 1
    reached = v >= target
    return {"fi_number": target, "years_to_fi": months / 12 if reached else None, "reached": reached,
            "progress_pct": min(100.0, current / target * 100) if target else 0.0,
            "coast_fi_now": current * (1 + real_r) ** 30 >= target,
            "lean_fi_number": target * 0.7, "fat_fi_number": target * 1.5, "real_return_pct": real_r * 100}


def monte_carlo(current: float, monthly: float, years: int, mean_return_pct: float, vol_pct: float,
                n_sims: int = 2000, goal: float | None = None, inflation_pct: float = 0.0,
                seed: int | None = 42, withdrawal_monthly: float = 0.0) -> dict:
    """Monthly lognormal simulation. Returns percentile bands per year and goal probability."""
    rng = np.random.default_rng(seed)
    mu, sigma = mean_return_pct / 100, vol_pct / 100
    m_mu = math.log(1 + mu) / 12 - (sigma ** 2) / 24
    m_sigma = sigma / math.sqrt(12)
    months = years * 12
    shocks = rng.normal(m_mu, m_sigma, size=(n_sims, months))
    growth = np.exp(shocks)
    values = np.full(n_sims, float(current))
    yearly = [np.percentile(values, [5, 25, 50, 75, 95])]
    depleted = np.zeros(n_sims, dtype=bool)
    for m in range(months):
        values = values * growth[:, m] + monthly - withdrawal_monthly
        depleted |= values <= 0
        values = np.maximum(values, 0)
        if (m + 1) % 12 == 0:
            yearly.append(np.percentile(values, [5, 25, 50, 75, 95]))
    deflator = [(1 + inflation_pct / 100) ** y for y in range(years + 1)]
    bands = [{"year": y, "p5": float(p[0]), "p25": float(p[1]), "p50": float(p[2]), "p75": float(p[3]),
              "p95": float(p[4]), "p50_real": float(p[2] / deflator[y])} for y, p in enumerate(yearly)]
    out = {"bands": bands, "n_sims": n_sims, "final_median": float(np.median(values)),
           "probability_depleted": float(depleted.mean() * 100)}
    if goal:
        out["goal_probability"] = float((values >= goal).mean() * 100)
    return out


def rebalance(current: dict[str, float], targets_pct: dict[str, float], band_pct: float = 5.0,
              new_money: float = 0.0, allow_sell: bool = True) -> dict:
    """Return per-key deviation and suggested trades. With allow_sell=False only new money is allocated."""
    total = sum(current.values()) + new_money
    keys = sorted(set(current) | set(targets_pct))
    rows, needs = [], False
    for k in keys:
        cur = current.get(k, 0.0)
        tgt = targets_pct.get(k, 0.0)
        cur_pct = cur / (total - new_money) * 100 if (total - new_money) else 0.0
        target_value = total * tgt / 100
        diff = target_value - cur
        out_of_band = abs(cur_pct - tgt) > band_pct
        needs |= out_of_band
        rows.append({"key": k, "current": cur, "current_pct": cur_pct, "target_pct": tgt,
                     "target_value": target_value, "diff": diff, "out_of_band": out_of_band})
    if not allow_sell:
        pos = {r["key"]: max(0.0, r["diff"]) for r in rows}
        s = sum(pos.values())
        for r in rows:
            r["trade"] = (pos[r["key"]] / s * new_money) if s else 0.0
    else:
        for r in rows:
            r["trade"] = r["diff"]
    return {"rows": rows, "needs_rebalance": needs, "total": total}


def emergency_fund(liquid: float, monthly_expenses: float, target_months: float = 6.0) -> dict:
    months = liquid / monthly_expenses if monthly_expenses > 0 else None
    return {"months_covered": months, "target_months": target_months,
            "target_amount": monthly_expenses * target_months,
            "gap": max(0.0, monthly_expenses * target_months - liquid),
            "status": None if months is None else ("ok" if months >= target_months else
                                                   "low" if months >= target_months / 2 else "critical")}


def required_monthly_for_goal(current: float, target: float, months: int, annual_return_pct: float) -> float:
    if months <= 0:
        return max(0.0, target - current)
    r = (1 + annual_return_pct / 100) ** (1 / 12) - 1
    fv_current = current * (1 + r) ** months
    if r == 0:
        return max(0.0, (target - fv_current) / months)
    return max(0.0, (target - fv_current) * r / ((1 + r) ** months - 1))


def mean(xs: Iterable[float]) -> float | None:
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None

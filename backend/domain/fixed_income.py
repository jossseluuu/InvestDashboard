"""Fixed income math (pure): deposits, remunerated accounts, Letras del Tesoro, bonds.

Rates are given in percent (e.g. 2.5 for 2.5 %). Results are Decimal.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta

from domain.money import D, ONE, ZERO, HUNDRED


def _years(start: date, end: date) -> Decimal:
    """Actual/actual year fraction: whole anniversaries + remaining days over that year's length."""
    if end <= start:
        return D(0)
    whole = relativedelta(end, start).years
    anchor = start + relativedelta(years=whole)
    nxt = start + relativedelta(years=whole + 1)
    return D(whole) + D((end - anchor).days) / D((nxt - anchor).days)


# ── Deposits / savings ────────────────────────────────────────────────────────

def deposit_value(principal, tae_pct, start: date, maturity: date | None, on: date,
                  compounding: str = "annual") -> Decimal:
    """Gross value of a term deposit on `on` (interest accrued, capped at maturity).
    compounding: 'annual' uses TAE as effective annual rate; 'simple' uses nominal simple interest."""
    p, r = D(principal), D(tae_pct) / HUNDRED
    if on <= start:
        return p
    end = min(on, maturity) if maturity else on
    t = _years(start, end)
    if compounding == "simple":
        return p * (ONE + r * t)
    return p * D(float(ONE + r) ** float(t))


def deposit_interest(principal, tae_pct, start: date, maturity: date, compounding: str = "annual") -> Decimal:
    return deposit_value(principal, tae_pct, start, maturity, maturity, compounding) - D(principal)


def savings_period_interest(balance, tae_pct, months: int = 1) -> Decimal:
    """Gross interest for `months` on a remunerated account with TAE (effective annual)."""
    r = D(tae_pct) / HUNDRED
    return D(balance) * (D(float(ONE + r) ** (months / 12)) - ONE)


def net_of_withholding(gross, rate_pct=19) -> Decimal:
    return D(gross) * (ONE - D(rate_pct) / HUNDRED)


# ── Letras del Tesoro (zero coupon, act/360 for ≤ 1 year) ─────────────────────

def bill_simple_yield(price, face, settle: date, maturity: date) -> Decimal:
    """Rentabilidad simple act/360 (convención del Tesoro para Letras ≤ 12 meses), en %."""
    days = (maturity - settle).days
    if days <= 0 or D(price) <= ZERO:
        return ZERO
    return (D(face) / D(price) - ONE) * D(360) / D(days) * HUNDRED


def bill_tae(price, face, settle: date, maturity: date) -> Decimal:
    days = (maturity - settle).days
    if days <= 0 or D(price) <= ZERO:
        return ZERO
    return (D(float(D(face) / D(price)) ** (365 / days)) - ONE) * HUNDRED


def bill_accreted_value(cost, face, purchase: date, maturity: date, on: date) -> Decimal:
    """Value accreting at constant yield from purchase cost to face value."""
    c, fv = D(cost), D(face)
    if on <= purchase or c <= ZERO:
        return c
    if on >= maturity:
        return fv
    frac = (on - purchase).days / (maturity - purchase).days
    return c * D(float(fv / c) ** frac)


# ── Bonds (fixed coupon) ──────────────────────────────────────────────────────

def coupon_dates(maturity: date, frequency: int, start: date, end: date) -> list[date]:
    """Coupon dates in (start, end], generated backwards from maturity."""
    step = relativedelta(months=12 // max(1, frequency))
    out, d = [], maturity
    while d > start:
        if d <= end:
            out.append(d)
        d = d - step
    return sorted(out)


def previous_coupon(maturity: date, frequency: int, on: date) -> date:
    step = relativedelta(months=12 // max(1, frequency))
    d = maturity
    while d > on:
        d = d - step
    return d


def accrued_interest(face, coupon_pct, frequency: int, maturity: date, on: date) -> Decimal:
    """Cupón corrido (act/act simplificado sobre el periodo de cupón)."""
    if on >= maturity:
        return ZERO
    prev = previous_coupon(maturity, frequency, on)
    nxt = prev + relativedelta(months=12 // max(1, frequency))
    period_days = (nxt - prev).days or 1
    coupon = D(face) * D(coupon_pct) / HUNDRED / D(frequency)
    return coupon * D((on - prev).days) / D(period_days)


def bond_price_from_yield(ytm_pct: float, coupon_pct: float, frequency: int, maturity: date,
                          settle: date, face: float = 100.0) -> float:
    """Dirty price per `face` given an annual effective yield (ISMA convention, act/act approx)."""
    y = ytm_pct / 100
    cf_dates = coupon_dates(maturity, frequency, settle, maturity)
    c = face * coupon_pct / 100 / frequency
    pv = 0.0
    for d in cf_dates:
        t = (d - settle).days / 365.0
        cf = c + (face if d == maturity else 0)
        pv += cf / (1 + y) ** t
    return pv


def bond_ytm(clean_price: float, coupon_pct: float, frequency: int, maturity: date, settle: date,
             face: float = 100.0) -> float | None:
    """Yield to maturity (TIR, % annual effective) by bisection on the dirty price."""
    if settle >= maturity:
        return None
    dirty = clean_price + float(accrued_interest(face, coupon_pct, frequency, maturity, settle))
    lo, hi = -0.99 * 100, 100.0
    f_lo = bond_price_from_yield(lo, coupon_pct, frequency, maturity, settle, face) - dirty
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = bond_price_from_yield(mid, coupon_pct, frequency, maturity, settle, face) - dirty
        if abs(f_mid) < 1e-9:
            return mid
        if (f_mid > 0) == (f_lo > 0):
            lo, f_lo = mid, f_mid
        else:
            hi = mid
    return (lo + hi) / 2


def bond_amortised_clean(cost_clean_pct, purchase: date, maturity: date, on: date) -> Decimal:
    """Clean price (% of par) pulled linearly to 100 at maturity — used when no market quote exists."""
    c = D(cost_clean_pct)
    if on <= purchase:
        return c
    if on >= maturity:
        return HUNDRED
    frac = D((on - purchase).days) / D((maturity - purchase).days)
    return c + (HUNDRED - c) * frac


def bond_coupon_schedule(face_total, coupon_pct, frequency: int, maturity: date, start: date,
                         end: date) -> list[dict]:
    coupon = D(face_total) * D(coupon_pct) / HUNDRED / D(frequency)
    rows = [{"date": d, "amount": coupon, "type": "coupon"} for d in coupon_dates(maturity, frequency, start, end)]
    if start < maturity <= end:
        rows.append({"date": maturity, "amount": D(face_total), "type": "maturity"})
    return rows

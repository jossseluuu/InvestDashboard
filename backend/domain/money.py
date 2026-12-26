"""Decimal helpers. All monetary math uses Decimal; floats only at the JSON boundary."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, getcontext
from typing import Any

getcontext().prec = 34

ZERO = Decimal("0")
ONE = Decimal("1")
CENT = Decimal("0.01")
HUNDRED = Decimal("100")


def D(value: Any) -> Decimal:
    """Coerce to Decimal (None/'' → 0). Floats go through repr() to avoid binary artefacts.
    Strings accept a decimal comma ("1234,56") when no dot is present."""
    if value is None or value == "":
        return ZERO
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        return Decimal(int(value))
    if isinstance(value, float):
        return Decimal(repr(value))
    if isinstance(value, int):
        return Decimal(value)
    s = str(value).strip().replace("\u00a0", "").replace(" ", "")
    if "," in s and "." not in s:
        s = s.replace(",", ".")
    return Decimal(s)


def q2(value: Any) -> Decimal:
    return D(value).quantize(CENT, rounding=ROUND_HALF_UP)


def q(value: Any, places: int = 6) -> Decimal:
    return D(value).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def f(value: Any, places: int = 2) -> float | None:
    """Decimal → float for JSON output (rounded)."""
    if value is None:
        return None
    return float(round(D(value), places))


def pct(part: Any, whole: Any) -> Decimal:
    w = D(whole)
    return (D(part) / w * HUNDRED) if w != ZERO else ZERO

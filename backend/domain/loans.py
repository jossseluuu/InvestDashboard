"""Loan amortisation (pure): French system with optional variable-rate revisions and prepayments."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta

from domain.money import D, ONE, ZERO, HUNDRED, q2


def french_payment(principal, annual_rate_pct, n_months: int) -> Decimal:
    p, n = D(principal), int(n_months)
    if n <= 0:
        return p
    i = D(annual_rate_pct) / HUNDRED / D(12)
    if i == ZERO:
        return p / D(n)
    return p * i / (ONE - (ONE + i) ** (-n))


def amortization_schedule(principal, annual_rate_pct, n_months: int, start: date,
                          rate_changes: list[tuple[date, float]] | None = None,
                          prepayments: list[tuple[date, float, str]] | None = None) -> list[dict]:
    """Return monthly rows: n, date, payment, interest, principal, balance, rate.

    rate_changes: [(effective_date, new_rate_pct)] — payment recalculated on remaining term.
    prepayments: [(date, amount, 'reduce_term'|'reduce_payment')]
    """
    rate_changes = sorted(rate_changes or [], key=lambda r: r[0])
    prepayments = sorted(prepayments or [], key=lambda r: r[0])
    balance, rate = D(principal), D(annual_rate_pct)
    payment = french_payment(balance, rate, n_months)
    rows: list[dict] = []
    k, remaining = 0, int(n_months)
    while balance > D("0.005") and k < n_months * 2:
        k += 1
        pay_date = start + relativedelta(months=k)
        for eff, new_rate in rate_changes:
            if pay_date - relativedelta(months=1) < eff <= pay_date and D(new_rate) != rate:
                rate = D(new_rate)
                payment = french_payment(balance, rate, remaining)
        i = rate / HUNDRED / D(12)
        interest = balance * i
        princ = min(balance, payment - interest)
        balance -= princ
        remaining -= 1
        prepaid = ZERO
        for pdate, amt, mode in prepayments:
            if pay_date - relativedelta(months=1) < pdate <= pay_date:
                amt_d = min(D(amt), balance)
                balance -= amt_d
                prepaid += amt_d
                if mode == "reduce_payment" and remaining > 0:
                    payment = french_payment(balance, rate, remaining)
        rows.append({"n": k, "date": pay_date, "payment": q2(interest + princ), "interest": q2(interest),
                     "principal": q2(princ), "prepayment": q2(prepaid), "balance": q2(max(balance, ZERO)),
                     "rate": rate})
        if remaining <= 0 and balance > D("0.005"):
            # rounding residue or reduce_term leftover handled by continuing
            payment = balance * (ONE + i)
    return rows


def outstanding_at(schedule: list[dict], principal, on: date) -> Decimal:
    bal = D(principal)
    for row in schedule:
        if row["date"] <= on:
            bal = row["balance"]
        else:
            break
    return bal


def loan_summary(schedule: list[dict], on: date) -> dict:
    paid = [r for r in schedule if r["date"] <= on]
    future = [r for r in schedule if r["date"] > on]
    return {
        "interest_paid": sum((r["interest"] for r in paid), ZERO),
        "principal_paid": sum((r["principal"] + r["prepayment"] for r in paid), ZERO),
        "interest_remaining": sum((r["interest"] for r in future), ZERO),
        "payments_remaining": len(future),
        "next_payment": future[0] if future else None,
        "end_date": schedule[-1]["date"] if schedule else None,
    }

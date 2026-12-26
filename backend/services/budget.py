"""Personal finance (F1–F3): auto-categorisation, monthly cash flow, savings rate, budgets."""

from __future__ import annotations

import re
from collections import defaultdict
from decimal import Decimal
from datetime import date

from sqlalchemy import select

from db import SessionLocal
from domain.money import D, ZERO
from models import Budget, Category, CategoryRule, Transaction
from services import fx as fxs


def auto_category(household_id: int, *texts: str | None) -> int | None:
    hay = " ".join(t for t in texts if t).lower()
    if not hay:
        return None
    rules = SessionLocal.execute(select(CategoryRule).where(CategoryRule.household_id == household_id)
                                 .order_by(CategoryRule.priority)).scalars()
    for r in rules:
        p = r.pattern
        if p.startswith("re:"):
            try:
                if re.search(p[3:], hay, re.IGNORECASE):
                    return r.category_id
            except re.error:
                continue
        elif p.lower() in hay:
            return r.category_id
    return None


def recategorize(household_id: int, only_uncategorized: bool = True) -> int:
    q = select(Transaction).where(Transaction.household_id == household_id,
                                  Transaction.type.in_(("income", "expense", "deposit", "withdrawal")))
    if only_uncategorized:
        q = q.where(Transaction.category_id.is_(None))
    n = 0
    for t in SessionLocal.execute(q).unique().scalars():
        c = auto_category(household_id, t.description, t.counterparty)
        if c and c != t.category_id:
            t.category_id = c
            n += 1
    SessionLocal.commit()
    return n


CASHFLOW_TYPES = ("income", "expense", "deposit", "withdrawal")


def cashflow(household_id: int, start: date, end: date, base: str = "EUR") -> dict:
    """Monthly income/expense by category. income/expense types count; deposits/withdrawals count only
    when categorised (e.g. bank imports)."""
    cats = {c.id: c for c in SessionLocal.execute(select(Category).where(Category.household_id == household_id)).scalars()}
    txs = SessionLocal.execute(select(Transaction).where(
        Transaction.household_id == household_id, Transaction.type.in_(CASHFLOW_TYPES),
        Transaction.date >= start, Transaction.date <= end)).unique().scalars()
    months: dict[str, dict] = defaultdict(lambda: {"income": ZERO, "expense": ZERO,
                                                   "by_category": defaultdict(lambda: ZERO)})
    uncategorized = 0
    for t in txs:
        cat = cats.get(t.category_id)
        if t.type in ("deposit", "withdrawal") and cat is None:
            continue
        if cat and cat.kind == "transfer":
            continue
        amt = fxs.convert(D(t.amount), t.currency, base, t.date)
        m = t.date.strftime("%Y-%m")
        is_income = t.type in ("income", "deposit") if cat is None else cat.kind == "income"
        if is_income:
            months[m]["income"] += amt
        else:
            months[m]["expense"] += amt
        months[m]["by_category"][cat.name if cat else "Sin categoría"] += amt if is_income else -amt
        if cat is None:
            uncategorized += 1
    rows = []
    for m in sorted(months):
        v = months[m]
        savings = v["income"] - v["expense"]
        rows.append({"month": m, "income": v["income"], "expense": v["expense"], "savings": savings,
                     "savings_rate_pct": (savings / v["income"] * 100) if v["income"] else None,
                     "by_category": dict(v["by_category"])})
    tot_in = sum((r["income"] for r in rows), ZERO)
    tot_out = sum((r["expense"] for r in rows), ZERO)
    by_cat = defaultdict(lambda: ZERO)
    for r in rows:
        for k, v in r["by_category"].items():
            by_cat[k] += v
    n_months = max(1, len(rows))
    return {"months": rows, "total_income": tot_in, "total_expense": tot_out,
            "avg_monthly_expense": tot_out / n_months, "avg_monthly_income": tot_in / n_months,
            "savings_rate_pct": ((tot_in - tot_out) / tot_in * 100) if tot_in else None,
            "by_category": dict(by_cat), "uncategorized": uncategorized}


def budget_status(household_id: int, month: str, base: str = "EUR") -> list[dict]:
    y, m = map(int, month.split("-"))
    start = date(y, m, 1)
    end = date(y + (m == 12), (m % 12) + 1, 1)
    from datetime import timedelta
    cf = cashflow(household_id, start, end - timedelta(days=1), base)
    spent = defaultdict(lambda: ZERO)
    for r in cf["months"]:
        for k, v in r["by_category"].items():
            spent[k] += -v
    cats = {c.id: c for c in SessionLocal.execute(select(Category).where(Category.household_id == household_id)).scalars()}
    budgets = SessionLocal.execute(select(Budget).where(Budget.household_id == household_id,
                                                        (Budget.month == month) | (Budget.month.is_(None)))).scalars()
    chosen: dict[int, Budget] = {}
    for b in budgets:
        if b.category_id not in chosen or b.month == month:
            chosen[b.category_id] = b
    out = []
    for cid, b in chosen.items():
        c = cats.get(cid)
        if not c:
            continue
        s = spent.get(c.name, ZERO)
        out.append({"budget_id": b.id, "category_id": cid, "category": c.name, "icon": c.icon, "budget": b.amount,
                    "spent": s, "remaining": b.amount - s, "pct": (s / b.amount * 100) if b.amount else None,
                    "exceeded": s > b.amount, "month_specific": b.month is not None})
    return sorted(out, key=lambda r: -(r["pct"] or 0))


def transfer_suggestions(household_id: int, days: int = 4, limit: int = 100) -> list[dict]:
    """Pairs that look like a transfer between two own accounts but were imported as expense + income
    (they inflate both sides of the cash flow). Same currency and amount, different accounts, ≤ `days` apart."""
    rows = SessionLocal.execute(select(Transaction).where(
        Transaction.household_id == household_id, Transaction.link_id.is_(None),
        Transaction.type.in_(("income", "expense", "deposit", "withdrawal")))
        .order_by(Transaction.date)).scalars().all()
    incoming: dict[tuple[str, Decimal], list[Transaction]] = defaultdict(list)
    for t in rows:
        if t.type in ("income", "deposit"):
            incoming[(t.currency, D(t.amount))].append(t)
    used: set[int] = set()
    out = []
    for t in rows:
        if t.type not in ("expense", "withdrawal"):
            continue
        for cand in incoming.get((t.currency, D(t.amount)), []):
            if cand.id in used or cand.account_id == t.account_id or abs((cand.date - t.date).days) > days:
                continue
            used.add(cand.id)
            out.append({"out": {"id": t.id, "date": t.date, "account_id": t.account_id, "description": t.description},
                        "in": {"id": cand.id, "date": cand.date, "account_id": cand.account_id,
                               "description": cand.description},
                        "amount": D(t.amount), "currency": t.currency})
            break
        if len(out) >= limit:
            break
    return out


def link_as_transfer(household_id: int, out_id: int, in_id: int, link_id: str) -> None:
    t_out, t_in = SessionLocal.get(Transaction, out_id), SessionLocal.get(Transaction, in_id)
    if not t_out or not t_in or t_out.household_id != household_id or t_in.household_id != household_id:
        raise ValueError("Movimiento no encontrado")
    if t_out.account_id == t_in.account_id:
        raise ValueError("Las dos cuentas deben ser distintas")
    if t_out.type not in ("expense", "withdrawal") or t_in.type not in ("income", "deposit"):
        raise ValueError("Se necesita un cargo en una cuenta y un abono en la otra")
    for t, typ in ((t_out, "transfer_out"), (t_in, "transfer_in")):
        t.type, t.link_id, t.category_id = typ, link_id, None

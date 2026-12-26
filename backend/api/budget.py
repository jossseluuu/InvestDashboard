"""Budget API (F1–F3): categories, rules, budgets, cash flow and savings rate."""

from __future__ import annotations

from datetime import date, timedelta

from flask import Blueprint, g, request
from sqlalchemy import select

from api.common import body, err, ok, owned, parse_date, parse_dec, to_dict
from db import SessionLocal
from models import Budget, Category, CategoryRule, Transaction
from services import budget as bs

bp = Blueprint("budget", __name__, url_prefix="/api/budget")


@bp.get("/categories")
def categories():
    rows = SessionLocal.execute(select(Category).where(Category.household_id == g.household_id)
                                .order_by(Category.kind, Category.name)).scalars()
    return ok([to_dict(c) for c in rows])


@bp.post("/categories")
def add_category():
    d = body()
    if d.get("kind", "expense") not in ("income", "expense", "transfer") or not d.get("name"):
        return err("Nombre y tipo (income/expense/transfer) obligatorios")
    c = Category(household_id=g.household_id, name=d["name"][:80], kind=d.get("kind", "expense"),
                 icon=d.get("icon"), color=d.get("color"), parent_id=d.get("parent_id"))
    SessionLocal.add(c)
    SessionLocal.commit()
    return ok(to_dict(c), 201)


@bp.put("/categories/<int:cid>")
def upd_category(cid: int):
    c = owned(Category, cid)
    d = body()
    for k in ("name", "icon", "color", "parent_id"):
        if k in d:
            setattr(c, k, d[k])
    if d.get("kind") in ("income", "expense", "transfer"):
        c.kind = d["kind"]
    SessionLocal.commit()
    return ok(to_dict(c))


@bp.delete("/categories/<int:cid>")
def del_category(cid: int):
    SessionLocal.delete(owned(Category, cid))
    SessionLocal.commit()
    return ok({"deleted": cid})


@bp.get("/rules")
def rules():
    rows = SessionLocal.execute(select(CategoryRule).where(CategoryRule.household_id == g.household_id)
                                .order_by(CategoryRule.priority)).scalars()
    return ok([to_dict(r) for r in rows])


@bp.post("/rules")
def add_rule():
    d = body()
    owned(Category, d.get("category_id"))
    if not d.get("pattern"):
        return err("Falta el patrón")
    r = CategoryRule(household_id=g.household_id, pattern=d["pattern"][:200], category_id=int(d["category_id"]),
                     priority=int(d.get("priority", 50)))
    SessionLocal.add(r)
    SessionLocal.commit()
    if d.get("apply"):
        bs.recategorize(g.household_id, only_uncategorized=True)
    return ok(to_dict(r), 201)


@bp.delete("/rules/<int:rid>")
def del_rule(rid: int):
    SessionLocal.delete(owned(CategoryRule, rid))
    SessionLocal.commit()
    return ok({"deleted": rid})


@bp.post("/recategorize")
def recategorize():
    n = bs.recategorize(g.household_id, only_uncategorized=request.args.get("all") != "1")
    return ok({"updated": n})


@bp.get("/budgets")
def budgets():
    month = request.args.get("month") or date.today().strftime("%Y-%m")
    return ok({"month": month, "items": bs.budget_status(g.household_id, month, g.user.household.base_currency)})


@bp.put("/budgets")
def set_budget():
    d = body()
    owned(Category, d.get("category_id"))
    month = d.get("month") or None
    b = SessionLocal.execute(select(Budget).where(Budget.household_id == g.household_id,
                                                  Budget.category_id == int(d["category_id"]),
                                                  Budget.month.is_(None) if month is None else Budget.month == month)).scalar()
    if d.get("amount") in (None, "", 0, "0"):
        if b:
            SessionLocal.delete(b)
        SessionLocal.commit()
        return ok({"deleted": True})
    b = b or Budget(household_id=g.household_id, category_id=int(d["category_id"]), month=month)
    b.amount = parse_dec(d["amount"], "amount", True, True)
    SessionLocal.add(b)
    SessionLocal.commit()
    return ok(to_dict(b))


@bp.get("/cashflow")
def cashflow():
    end = parse_date(request.args.get("to"), "to", False) or date.today()
    start = parse_date(request.args.get("from"), "from", False) or (end - timedelta(days=365))
    return ok(bs.cashflow(g.household_id, start, end, g.user.household.base_currency))


@bp.get("/transfer-suggestions")
def transfer_suggestions():
    return ok(bs.transfer_suggestions(g.household_id, int(request.args.get("days", 4))))


@bp.post("/link-transfer")
def link_transfer():
    import uuid
    from services.snapshots import mark_dirty
    d = body()
    pairs = d.get("pairs") or [{"out_id": d.get("out_id"), "in_id": d.get("in_id")}]
    done = 0
    for p in pairs:
        try:
            bs.link_as_transfer(g.household_id, int(p["out_id"]), int(p["in_id"]), uuid.uuid4().hex[:16])
            done += 1
        except (ValueError, KeyError, TypeError) as e:
            SessionLocal.rollback()
            return err(str(e))
    earliest = min((SessionLocal.get(Transaction, int(p["out_id"])).date for p in pairs), default=None)
    if earliest:
        mark_dirty(g.household_id, earliest)
    SessionLocal.commit()
    return ok({"linked": done})

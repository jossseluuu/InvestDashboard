"""Planning API (E1–E6): goals, target allocation & rebalancing, FIRE, projections, Monte Carlo, DCA,
emergency fund."""

from __future__ import annotations

from datetime import date, timedelta

from dateutil.relativedelta import relativedelta
from flask import Blueprint, g, request
from sqlalchemy import select

from api.common import ApiError, body, err, ok, owned, parse_date, parse_dec, to_dict
from api.views import _book, goal_progress
from db import SessionLocal
from domain import analytics as an
from domain.money import D, ZERO
from models import Asset, Goal, RecurringContribution, TargetAllocation, Transaction
from services import performance
from services.budget import cashflow

bp = Blueprint("planning", __name__, url_prefix="/api/planning")


# ── goals ────────────────────────────────────────────────────────────────────

@bp.get("/goals")
def goals():
    book = _book()
    return ok(goal_progress(book, book.summary()))


def _goal_apply(gl: Goal, data: dict) -> None:
    if "name" in data:
        gl.name = str(data["name"])[:120]
    if "kind" in data:
        gl.kind = data["kind"]
    if "target_amount" in data:
        gl.target_amount = parse_dec(data["target_amount"], "target_amount", True, True)
    if "target_date" in data:
        gl.target_date = parse_date(data["target_date"], "target_date", False)
    for k in ("monthly_contribution", "expected_return_pct"):
        if k in data:
            setattr(gl, k, parse_dec(data[k], k))
    for k in ("account_ids", "asset_ids"):
        if k in data:
            setattr(gl, k, [int(x) for x in (data[k] or [])])
    for k in ("priority", "color", "notes"):
        if k in data:
            setattr(gl, k, data[k])


@bp.post("/goals")
def add_goal():
    data = body()
    if not data.get("name") or data.get("target_amount") in (None, ""):
        return err("Nombre e importe objetivo son obligatorios")
    gl = Goal(household_id=g.household_id, name="", target_amount=D(0))
    _goal_apply(gl, data)
    SessionLocal.add(gl)
    SessionLocal.commit()
    return ok(to_dict(gl), 201)


@bp.put("/goals/<int:gid>")
def upd_goal(gid: int):
    gl = owned(Goal, gid)
    _goal_apply(gl, body())
    SessionLocal.commit()
    return ok(to_dict(gl))


@bp.delete("/goals/<int:gid>")
def del_goal(gid: int):
    SessionLocal.delete(owned(Goal, gid))
    SessionLocal.commit()
    return ok({"deleted": gid})


# ── targets & rebalance ──────────────────────────────────────────────────────

@bp.get("/targets")
def targets():
    rows = SessionLocal.execute(select(TargetAllocation).where(TargetAllocation.household_id == g.household_id)).scalars()
    return ok([to_dict(r) for r in rows])


@bp.put("/targets")
def set_targets():
    data = body()
    dim = data.get("dimension", "asset_class")
    items = data.get("targets") or []
    total = sum((D(i.get("target_pct", 0)) for i in items), ZERO)
    if items and abs(total - 100) > D("0.01"):
        return err(f"Los objetivos deben sumar 100 % (suman {total} %)")
    SessionLocal.query(TargetAllocation).filter_by(household_id=g.household_id, dimension=dim).delete()
    for i in items:
        SessionLocal.add(TargetAllocation(household_id=g.household_id, dimension=dim, key=str(i["key"]),
                                          target_pct=D(i["target_pct"]), band_pct=D(i.get("band_pct", 5))))
    SessionLocal.commit()
    return targets()


@bp.get("/rebalance")
def rebalance():
    dim = request.args.get("dimension", "asset_class")
    new_money = float(request.args.get("new_money", 0) or 0)
    allow_sell = request.args.get("allow_sell", "1") == "1"
    tg = list(SessionLocal.execute(select(TargetAllocation).where(TargetAllocation.household_id == g.household_id,
                                                                  TargetAllocation.dimension == dim)).scalars())
    if not tg:
        return ok({"rows": [], "needs_rebalance": False, "configured": False})
    s = _book().summary()
    if dim == "asset_class":
        current = {k: float(v) for k, v in s["breakdowns"]["asset_class"].items()}
    else:
        current = {}
        for r in s["holdings"]:
            if not r["is_liability"]:
                current[str(r["asset_id"])] = current.get(str(r["asset_id"]), 0.0) + float(r["value_base"])
    band = float(max((t.band_pct for t in tg), default=D(5)))
    res = an.rebalance(current, {t.key: float(t.target_pct) for t in tg}, band, new_money, allow_sell)
    res["configured"] = True
    res["note"] = ("Vender para rebalancear puede generar ganancias patrimoniales. Considera rebalancear con "
                   "aportaciones nuevas o mediante traspasos entre fondos (sin tributar).")
    return ok(res)


# ── simulators ───────────────────────────────────────────────────────────────

def _defaults() -> dict:
    book = _book()
    s = book.summary()
    cf = cashflow(g.household_id, date.today() - timedelta(days=365), date.today(), book.base)
    perf = performance.overview(g.household_id)
    vol = (perf.get("risk") or {}).get("volatility_pct") if not perf.get("empty") else None
    return {"net_worth": float(s["net_worth"]), "investable": float(s["assets_total"]),
            "monthly_expenses": float(cf["avg_monthly_expense"]) or None,
            "monthly_savings": float(cf["avg_monthly_income"] - cf["avg_monthly_expense"]) if cf["months"] else None,
            "historical_volatility_pct": vol}


@bp.get("/defaults")
def defaults():
    return ok(_defaults())


@bp.post("/projection")
def projection():
    d = body()
    rows = an.compound_projection(float(d.get("current", 0)), float(d.get("monthly", 0)),
                                  float(d.get("annual_return_pct", 5)), int(d.get("years", 20)),
                                  float(d.get("inflation_pct", 2)), float(d.get("contribution_growth_pct", 0)))
    return ok(rows)


@bp.post("/fire")
def fire():
    d = body()
    res = an.fire_plan(float(d.get("annual_expenses", 24000)), float(d.get("current", 0)),
                       float(d.get("monthly_saving", 0)), float(d.get("annual_return_pct", 6)),
                       float(d.get("swr_pct", 4)), float(d.get("inflation_pct", 2)))
    res["projection"] = an.compound_projection(float(d.get("current", 0)), float(d.get("monthly_saving", 0)),
                                               float(d.get("annual_return_pct", 6)),
                                               int(min(60, (res["years_to_fi"] or 40) + 5)),
                                               float(d.get("inflation_pct", 2)))
    return ok(res)


@bp.post("/montecarlo")
def montecarlo():
    d = body()
    n = min(int(d.get("n_sims", 3000)), 20000)
    res = an.monte_carlo(float(d.get("current", 0)), float(d.get("monthly", 0)), int(min(60, d.get("years", 20))),
                         float(d.get("mean_return_pct", 6)), float(d.get("volatility_pct", 15)), n,
                         float(d["goal"]) if d.get("goal") else None, float(d.get("inflation_pct", 2)),
                         seed=d.get("seed"), withdrawal_monthly=float(d.get("withdrawal_monthly", 0)))
    return ok(res)


@bp.get("/emergency")
def emergency():
    book = _book()
    s = book.summary()
    hh = g.user.household
    cf = cashflow(g.household_id, date.today() - timedelta(days=180), date.today(), book.base)
    monthly = float(request.args.get("monthly_expenses") or cf["avg_monthly_expense"] or
                    (hh.settings or {}).get("monthly_expenses", 0) or 0)
    immediate = sum((float(c["value_base"]) for c in s["cash"] if c["value_base"] > 0), 0.0)
    days = sum((float(r["value_base"]) for r in s["holdings"] if r["liquidity"] in ("immediate", "days")
                and r["asset_class"] in ("cash_equivalent", "fixed_income") and not r["is_liability"]), 0.0)
    months_target = float(request.args.get("target_months") or (hh.settings or {}).get("emergency_months", 6))
    res = an.emergency_fund(immediate + days, monthly, months_target)
    res.update({"immediate": immediate, "near_cash": days, "monthly_expenses": monthly})
    return ok(res)


@bp.put("/settings")
def planning_settings():
    data = body()
    hh = g.user.household
    s = dict(hh.settings or {})
    for k in ("monthly_expenses", "emergency_months", "expected_return_pct", "inflation_pct", "swr_pct"):
        if k in data:
            s[k] = data[k]
    hh.settings = s
    SessionLocal.commit()
    return ok({k: s.get(k) for k in ("monthly_expenses", "emergency_months", "expected_return_pct",
                                     "inflation_pct", "swr_pct")})


# ── DCA ──────────────────────────────────────────────────────────────────────

def _dca_progress(rc: RecurringContribution) -> dict:
    step = {"weekly": relativedelta(weeks=1), "monthly": relativedelta(months=1),
            "quarterly": relativedelta(months=3), "yearly": relativedelta(years=1)}[rc.frequency]
    expected, d = 0, rc.start_date
    end = min(date.today(), rc.end_date or date.today())
    while d <= end:
        expected += 1
        d += step
    q = select(Transaction).where(Transaction.household_id == rc.household_id,
                                  Transaction.type.in_(("buy", "contribution")), Transaction.date >= rc.start_date)
    if rc.asset_id:
        q = q.where(Transaction.asset_id == rc.asset_id)
    elif rc.account_id:
        q = q.where(Transaction.account_id == rc.account_id)
    actual = list(SessionLocal.execute(q).unique().scalars())
    invested = sum((D(t.amount) for t in actual), ZERO)
    return {**to_dict(rc), "expected_count": expected, "expected_amount": D(rc.amount) * expected,
            "actual_count": len(actual), "actual_amount": invested,
            "next_date": d if (not rc.end_date or d <= rc.end_date) else None,
            "asset_name": (SessionLocal.get(Asset, rc.asset_id).name if rc.asset_id else None)}


@bp.get("/dca")
def dca():
    rows = SessionLocal.execute(select(RecurringContribution).where(
        RecurringContribution.household_id == g.household_id)).scalars()
    return ok([_dca_progress(r) for r in rows])


@bp.post("/dca")
def add_dca():
    d = body()
    if d.get("frequency", "monthly") not in ("weekly", "monthly", "quarterly", "yearly"):
        return err("Frecuencia no válida")
    if d.get("asset_id"):
        owned(Asset, d["asset_id"])
    rc = RecurringContribution(household_id=g.household_id, asset_id=d.get("asset_id"), account_id=d.get("account_id"),
                               amount=parse_dec(d.get("amount"), "amount", True, True),
                               currency=(d.get("currency") or "EUR").upper(), frequency=d.get("frequency", "monthly"),
                               day=int(d.get("day", 1)), start_date=parse_date(d.get("start_date")),
                               end_date=parse_date(d.get("end_date"), "end_date", False), notes=d.get("notes"))
    SessionLocal.add(rc)
    SessionLocal.commit()
    return ok(_dca_progress(rc), 201)


@bp.put("/dca/<int:rid>")
def upd_dca(rid: int):
    rc = owned(RecurringContribution, rid)
    d = body()
    if "amount" in d:
        rc.amount = parse_dec(d["amount"], "amount", True, True)
    if "active" in d:
        rc.active = bool(d["active"])
    if "end_date" in d:
        rc.end_date = parse_date(d["end_date"], "end_date", False)
    if "notes" in d:
        rc.notes = d["notes"]
    SessionLocal.commit()
    return ok(_dca_progress(rc))


@bp.delete("/dca/<int:rid>")
def del_dca(rid: int):
    SessionLocal.delete(owned(RecurringContribution, rid))
    SessionLocal.commit()
    return ok({"deleted": rid})

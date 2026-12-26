"""Read-side views: dashboard, holdings, performance, income, calendar, analysis (C1–C10, I1)."""

from __future__ import annotations

from datetime import date, timedelta

from flask import Blueprint, g, request
from sqlalchemy import func, select

from api.common import ok, parse_date
from db import SessionLocal
from domain import analytics as an
from domain.money import D, ZERO
from models import AlertEvent, Goal
from services import insights, performance
from services.budget import cashflow
from services.snapshots import rebuild
from services.valuation import Book

bp = Blueprint("views", __name__, url_prefix="/api")


def _book() -> Book:
    view = request.args.get("view", "household")
    user_id = g.user.id if view == "me" else (int(view[5:]) if view.startswith("user:") else None)
    if user_id and user_id not in {u.id for u in g.user.household.users}:
        user_id = g.user.id
    return Book(SessionLocal, g.household_id, base=request.args.get("currency"), user_id=user_id)


def goal_progress(book: Book, summary: dict) -> list[dict]:
    out = []
    by_account = {}
    for r in summary["holdings"]:
        by_account[r["account_id"]] = by_account.get(r["account_id"], ZERO) + r["value_base"]
    for c in summary["cash"]:
        by_account[c["account_id"]] = by_account.get(c["account_id"], ZERO) + c["value_base"]
    for gl in SessionLocal.execute(select(Goal).where(Goal.household_id == book.household_id)
                                   .order_by(Goal.priority)).scalars():
        if gl.account_ids:
            current = sum((by_account.get(int(a), ZERO) for a in gl.account_ids), ZERO)
        elif gl.asset_ids:
            current = sum((r["value_base"] for r in summary["holdings"] if r["asset_id"] in set(map(int, gl.asset_ids))), ZERO)
        elif gl.kind == "emergency":
            current = sum((c["value_base"] for c in summary["cash"]), ZERO)
        else:
            current = summary["net_worth"]
        target = D(gl.target_amount)
        months = None
        if gl.target_date:
            months = max(0, (gl.target_date.year - date.today().year) * 12 + gl.target_date.month - date.today().month)
        needed = an.required_monthly_for_goal(float(current), float(target), months or 0,
                                              float(gl.expected_return_pct or 0)) if months is not None else None
        out.append({"id": gl.id, "name": gl.name, "kind": gl.kind, "target": target, "current": current,
                    "progress_pct": min(D(100), current / target * 100) if target else ZERO,
                    "target_date": gl.target_date, "months_left": months, "monthly_needed": needed,
                    "monthly_contribution": gl.monthly_contribution, "color": gl.color, "notes": gl.notes,
                    "on_track": (needed is None or gl.monthly_contribution is None
                                 or float(gl.monthly_contribution) >= needed)})
    return out


@bp.get("/dashboard")
def dashboard():
    book = _book()
    s = book.summary()
    today = date.today()
    cf = cashflow(g.household_id, today - timedelta(days=180), today, book.base)
    liquid = sum((c["value_base"] for c in s["cash"] if c["value_base"] > 0), ZERO) + \
        sum((r["value_base"] for r in s["holdings"] if r["liquidity"] == "immediate" and not r["is_liability"]), ZERO)
    monthly_exp = float(cf["avg_monthly_expense"]) if cf["months"] else float(
        (g.user.household.settings or {}).get("monthly_expenses", 0) or 0)
    movers = sorted([r for r in s["holdings"] if r["day_change_base"]], key=lambda r: -abs(r["day_change_base"]))[:6]
    unread = SessionLocal.execute(select(func.count(AlertEvent.id)).where(
        AlertEvent.household_id == g.household_id, AlertEvent.read.is_(False))).scalar()
    upcoming = insights.calendar(book, today, today + timedelta(days=45))[:12]
    summary = {k: v for k, v in s.items() if k not in ("holdings", "cash")}
    return ok({
        "summary": summary,
        "holdings": s["holdings"], "cash": s["cash"],
        "movers": movers,
        "goals": goal_progress(book, s),
        "emergency_fund": an.emergency_fund(float(liquid), monthly_exp,
                                            float((g.user.household.settings or {}).get("emergency_months", 6))),
        "cashflow_recent": {k: cf[k] for k in ("total_income", "total_expense", "savings_rate_pct",
                                              "avg_monthly_expense")},
        "unread_alerts": unread, "upcoming": upcoming,
    })


@bp.get("/holdings")
def holdings():
    book = _book()
    on = parse_date(request.args.get("date"), "date", False) or date.today()
    s = book.summary(on)
    return ok({"date": on, "base": s["base"], "holdings": s["holdings"], "cash": s["cash"],
               "net_worth": s["net_worth"]})


@bp.get("/performance")
def perf():
    return ok(performance.overview(g.household_id, request.args.get("benchmark")))


@bp.get("/performance/benchmarks")
def benchmarks():
    return ok([{"symbol": k, "name": v} for k, v in performance.BENCHMARKS.items()])


@bp.post("/snapshots/rebuild")
def snapshots_rebuild():
    start = parse_date(request.args.get("from"), "from", False)
    n = rebuild(g.household_id, start)
    return ok({"rows": n})


@bp.get("/income")
def income():
    book = _book()
    year = request.args.get("year")
    return ok({"history": insights.passive_income(book, int(year) if year else None),
               "forecast": insights.income_forecast(book, int(request.args.get("months", 12)))})


@bp.get("/calendar")
def cal():
    book = _book()
    start = parse_date(request.args.get("from"), "from", False) or date.today() - timedelta(days=7)
    end = parse_date(request.args.get("to"), "to", False) or date.today() + timedelta(days=365)
    return ok(insights.calendar(book, start, end))


@bp.get("/analysis/lookthrough")
def lookthrough():
    return ok(insights.lookthrough(_book()))


@bp.get("/analysis/fees")
def fees():
    return ok(insights.fees_report(_book()))


@bp.get("/analysis/correlations")
def correlations():
    book = _book()
    h = book.holdings()
    start = date.today() - timedelta(days=int(request.args.get("days", 365)))
    return ok(performance.correlations(h["assets"], start))


@bp.get("/analysis/exposure")
def exposure():
    s = _book().summary()
    return ok({"breakdowns": s["breakdowns"], "net_worth": s["net_worth"], "assets_total": s["assets_total"],
               "liabilities_total": s["liabilities_total"]})

"""Alert evaluation (H1–H4) and periodic summaries.

Kinds: price_above, price_below, change_pct (daily move ≥ |x| %), maturity (days before), rebalance (band),
net_worth_below, cash_below, budget_exceeded. Automatic (no config needed): maturities within 15 days.
Events are de-duplicated with a dedupe_key and a per-alert cooldown.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from sqlalchemy import select

from db import SessionLocal
from domain import analytics as an
from domain.money import D, ZERO
from models import Alert, AlertEvent, Household, TargetAllocation, User
from services import notifier
from services.budget import budget_status
from services.valuation import Book

log = logging.getLogger(__name__)


def _emit(hh_id: int, alert: Alert | None, kind: str, title: str, message: str, dedupe: str,
          channels: list[str], user: User | None) -> AlertEvent | None:
    exists = SessionLocal.execute(select(AlertEvent).where(AlertEvent.household_id == hh_id,
                                                           AlertEvent.dedupe_key == dedupe)).scalar()
    if exists:
        return None
    delivered = notifier.deliver(channels, title, message, (user.settings if user else None) or {})
    ev = AlertEvent(household_id=hh_id, alert_id=alert.id if alert else None, kind=kind, title=title,
                    message=message, dedupe_key=dedupe, delivered=delivered)
    SessionLocal.add(ev)
    if alert:
        alert.last_triggered_at = datetime.utcnow()
    return ev


def evaluate_household(hh_id: int) -> list[AlertEvent]:
    book = Book(SessionLocal, hh_id)
    s = book.summary()
    today = date.today()
    events: list[AlertEvent] = []
    by_asset = {r["asset_id"]: r for r in s["holdings"]}
    owner = SessionLocal.execute(select(User).where(User.household_id == hh_id, User.role == "owner")).scalars().first()
    for al in SessionLocal.execute(select(Alert).where(Alert.household_id == hh_id, Alert.active.is_(True))).scalars():
        if al.last_triggered_at and datetime.utcnow() - al.last_triggered_at < timedelta(hours=al.cooldown_hours):
            continue
        p = al.params or {}
        user = SessionLocal.get(User, al.user_id) if al.user_id else owner
        ch = al.channels or ["in_app"]
        r = by_asset.get(al.asset_id) if al.asset_id else None
        try:
            if al.kind in ("price_above", "price_below") and r and r["price"] is not None:
                thr = D(p["threshold"])
                hit = r["price"] >= thr if al.kind == "price_above" else r["price"] <= thr
                if hit:
                    word = "supera" if al.kind == "price_above" else "cae por debajo de"
                    ev = _emit(hh_id, al, al.kind, f"{r['name']}: precio {word} {thr}",
                               f"Precio actual {r['price']:.4f} {r['price_currency']}.",
                               f"a{al.id}:{today}", ch, user)
                    events += [ev] if ev else []
            elif al.kind == "change_pct" and r and r["price"] and r.get("day_change_base") is not None:
                prev_val = D(r["value_base"]) - D(r["day_change_base"])
                chg = (D(r["day_change_base"]) / prev_val * 100) if prev_val else ZERO
                if abs(chg) >= D(p.get("threshold", 5)):
                    ev = _emit(hh_id, al, al.kind, f"{r['name']}: movimiento de {chg:+.2f} % hoy",
                               f"Variación diaria {D(r['day_change_base']):+.2f} {s['base']}.",
                               f"a{al.id}:{today}", ch, user)
                    events += [ev] if ev else []
            elif al.kind == "net_worth_below" and s["net_worth"] < D(p["threshold"]):
                ev = _emit(hh_id, al, al.kind, "Patrimonio neto por debajo del umbral",
                           f"Patrimonio actual {s['net_worth']:.2f} {s['base']} < {p['threshold']}.",
                           f"a{al.id}:{today}", ch, user)
                events += [ev] if ev else []
            elif al.kind == "cash_below":
                cash = sum((c["value_base"] for c in s["cash"]), ZERO)
                if cash < D(p["threshold"]):
                    ev = _emit(hh_id, al, al.kind, "Liquidez por debajo del umbral",
                               f"Efectivo total {cash:.2f} {s['base']}.", f"a{al.id}:{today}", ch, user)
                    events += [ev] if ev else []
            elif al.kind == "rebalance":
                tg = SessionLocal.execute(select(TargetAllocation).where(TargetAllocation.household_id == hh_id,
                                                                         TargetAllocation.dimension == "asset_class")).scalars().all()
                if tg:
                    cur = {k: float(v) for k, v in s["breakdowns"]["asset_class"].items()}
                    res = an.rebalance(cur, {t.key: float(t.target_pct) for t in tg},
                                       float(p.get("band_pct", tg[0].band_pct)))
                    off = [x for x in res["rows"] if x["out_of_band"]]
                    if off:
                        msg = "; ".join(f"{x['key']}: {x['current_pct']:.1f} % (objetivo {x['target_pct']:.0f} %)" for x in off)
                        ev = _emit(hh_id, al, al.kind, "Cartera fuera de la asignación objetivo", msg,
                                   f"a{al.id}:{today.isocalendar()[1]}:{today.year}", ch, user)
                        events += [ev] if ev else []
            elif al.kind == "budget_exceeded":
                month = today.strftime("%Y-%m")
                for b in budget_status(hh_id, month, book.base):
                    if b["exceeded"]:
                        ev = _emit(hh_id, al, al.kind, f"Presupuesto superado: {b['category']}",
                                   f"Gastado {b['spent']:.2f} de {b['budget']:.2f} {book.base} en {month}.",
                                   f"a{al.id}:{month}:{b['category_id']}", ch, user)
                        events += [ev] if ev else []
            elif al.kind == "maturity":
                days = int(p.get("days_before", 15))
                events += _maturities(hh_id, book, s, days, ch, user, al)
        except (KeyError, ValueError, TypeError) as exc:
            log.warning("alert %s misconfigured: %s", al.id, exc)
    # automatic maturity notices (in-app only) even without explicit alerts
    events += _maturities(hh_id, book, s, 15, ["in_app"], owner, None)
    SessionLocal.commit()
    return events


def _maturities(hh_id, book, s, days, ch, user, al) -> list[AlertEvent]:
    out = []
    today = date.today()
    for r in s["holdings"]:
        if r["maturity_date"] and not r["closed"]:
            mat = date.fromisoformat(r["maturity_date"])
            if today <= mat <= today + timedelta(days=days):
                ev = _emit(hh_id, al, "maturity", f"Vence pronto: {r['name']}",
                           f"Vencimiento el {mat:%d/%m/%Y} ({(mat - today).days} días). Valor {r['value_base']:.2f} {s['base']}. "
                           "Decide si renovar o traspasar el capital.", f"mat:{r['asset_id']}:{mat}", ch, user)
                out += [ev] if ev else []
    return out


def evaluate_all() -> int:
    n = 0
    for (hid,) in SessionLocal.execute(select(Household.id)).all():
        try:
            n += len(evaluate_household(hid))
        except Exception as exc:
            log.exception("alerts household %s: %s", hid, exc)
            SessionLocal.rollback()
    SessionLocal.remove()
    return n


def summary_text(hh_id: int, period: str = "semanal") -> str:
    from services import performance
    book = Book(SessionLocal, hh_id)
    s = book.summary()
    perf = performance.overview(hh_id)
    lines = [f"Resumen {period} — {date.today():%d/%m/%Y}",
             f"Patrimonio neto: {s['net_worth']:,.2f} {s['base']}",
             f"Activos: {s['assets_total']:,.2f} · Deudas: {s['liabilities_total']:,.2f}",
             f"Variación hoy: {s['day_change']:+,.2f} ({s['day_change_pct']:+.2f} %)"]
    if not perf.get("empty"):
        p = perf["periods"]
        for k, label in (("1W", "7 días"), ("1M", "1 mes"), ("YTD", "Año")):
            v = p.get(k, {}).get("return_pct")
            if v is not None:
                lines.append(f"Rentabilidad {label}: {v:+.2f} %")
    top = sorted([r for r in s["holdings"] if r["day_change_base"]], key=lambda r: -abs(r["day_change_base"]))[:3]
    for r in top:
        lines.append(f"· {r['name']}: {r['day_change_base']:+,.2f}")
    if s["stale_assets"]:
        lines.append(f"Precios desactualizados: {', '.join(s['stale_assets'][:5])}")
    return "\n".join(lines)


def send_summaries(period: str) -> None:
    key = "weekly_summary" if period == "semanal" else "monthly_summary"
    for u in SessionLocal.execute(select(User)).scalars():
        if not (u.settings or {}).get(key):
            continue
        try:
            txt = summary_text(u.household_id, period)
            notifier.deliver(["telegram", "email"], f"Resumen {period}", txt, u.settings or {})
        except Exception as exc:
            log.warning("summary for user %s failed: %s", u.id, exc)
    SessionLocal.remove()

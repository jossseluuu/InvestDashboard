"""Alerts API (H1–H4)."""

from __future__ import annotations

from flask import Blueprint, g, request
from sqlalchemy import select, update

from api.common import body, err, ok, owned, to_dict
from db import SessionLocal
from models import Alert, AlertEvent, Asset
from services import alerts as al
from services import notifier

bp = Blueprint("alerts", __name__, url_prefix="/api/alerts")
KINDS = ("price_above", "price_below", "change_pct", "maturity", "rebalance", "net_worth_below", "cash_below",
         "budget_exceeded")
CHANNELS = ("in_app", "telegram", "email")


@bp.get("")
def list_alerts():
    rows = SessionLocal.execute(select(Alert).where(Alert.household_id == g.household_id)).scalars()
    out = []
    for a in rows:
        d = to_dict(a)
        d["asset_name"] = SessionLocal.get(Asset, a.asset_id).name if a.asset_id else None
        out.append(d)
    return ok(out)


# kind -> (required numeric params, needs asset)
PARAMS = {"price_above": (("threshold",), True), "price_below": (("threshold",), True),
          "change_pct": ((), True), "net_worth_below": (("threshold",), False),
          "cash_below": (("threshold",), False), "maturity": ((), False), "rebalance": ((), False),
          "budget_exceeded": ((), False)}


def _check_params(kind: str, params: dict, asset_id) -> str | None:
    required, needs_asset = PARAMS.get(kind, ((), False))
    if needs_asset and not asset_id:
        return "Esta alerta necesita un activo"
    for k in required + tuple(k for k in ("threshold", "days_before", "band_pct") if k in params):
        try:
            float(params[k])
        except (KeyError, TypeError, ValueError):
            return f"Falta o no es válido el parámetro '{k}'"
    return None


@bp.post("")
def add_alert():
    d = body()
    if d.get("kind") not in KINDS:
        return err(f"Tipo de alerta no válido. Opciones: {', '.join(KINDS)}")
    if d.get("asset_id"):
        owned(Asset, d["asset_id"])
    problem = _check_params(d["kind"], d.get("params") or {}, d.get("asset_id"))
    if problem:
        return err(problem)
    chans = [c for c in (d.get("channels") or ["in_app"]) if c in CHANNELS] or ["in_app"]
    a = Alert(household_id=g.household_id, user_id=g.user.id, kind=d["kind"], asset_id=d.get("asset_id"),
              params=d.get("params") or {}, channels=chans, cooldown_hours=int(d.get("cooldown_hours", 24)))
    SessionLocal.add(a)
    SessionLocal.commit()
    return ok(to_dict(a), 201)


@bp.put("/<int:aid>")
def upd_alert(aid: int):
    a = owned(Alert, aid)
    d = body()
    if "active" in d:
        a.active = bool(d["active"])
    if "params" in d:
        problem = _check_params(a.kind, d["params"] or {}, a.asset_id)
        if problem:
            return err(problem)
        a.params = d["params"]
    if "channels" in d:
        a.channels = [c for c in d["channels"] if c in CHANNELS] or ["in_app"]
    if "cooldown_hours" in d:
        a.cooldown_hours = int(d["cooldown_hours"])
    SessionLocal.commit()
    return ok(to_dict(a))


@bp.delete("/<int:aid>")
def del_alert(aid: int):
    SessionLocal.delete(owned(Alert, aid))
    SessionLocal.commit()
    return ok({"deleted": aid})


@bp.get("/events")
def events():
    q = select(AlertEvent).where(AlertEvent.household_id == g.household_id)
    if request.args.get("unread") == "1":
        q = q.where(AlertEvent.read.is_(False))
    rows = SessionLocal.execute(q.order_by(AlertEvent.created_at.desc()).limit(200)).scalars()
    return ok([to_dict(e) for e in rows])


@bp.post("/events/read")
def mark_read():
    ids = body().get("ids")
    q = update(AlertEvent).where(AlertEvent.household_id == g.household_id)
    if ids:
        q = q.where(AlertEvent.id.in_([int(i) for i in ids]))
    SessionLocal.execute(q.values(read=True))
    SessionLocal.commit()
    return ok({"read": True})


@bp.post("/evaluate")
def evaluate_now():
    evs = al.evaluate_household(g.household_id)
    return ok({"new_events": len(evs)})


@bp.post("/test")
def test_channels():
    d = body()
    chans = [c for c in (d.get("channels") or ["telegram", "email"]) if c in CHANNELS]
    res = notifier.deliver(chans, "Prueba de notificación", "Si ves esto, el canal funciona.", g.user.settings or {})
    return ok(res)


@bp.get("/summary-preview")
def summary_preview():
    return ok({"text": al.summary_text(g.household_id, request.args.get("period", "semanal"))})

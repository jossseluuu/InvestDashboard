"""Assistant API (K1): opt-in, owner-controlled, read-only."""

from __future__ import annotations

from flask import Blueprint, g

from api.common import ApiError, body, err, ok
from db import SessionLocal
from models import Household
from security.auth import audit
from services import assistant as asst

bp = Blueprint("assistant", __name__, url_prefix="/api/assistant")


@bp.get("/status")
def status():
    return ok(asst.status(SessionLocal.get(Household, g.household_id)))


@bp.put("/consent")
def consent():
    if g.user.role != "owner":
        raise ApiError("Solo un titular (owner) puede activar o desactivar el asistente", 403)
    hh = SessionLocal.get(Household, g.household_id)
    enabled = bool(body().get("enabled"))
    hh.settings = {**(hh.settings or {}), "assistant_enabled": enabled}
    audit("assistant_consent", "household", hh.id, {"enabled": enabled})
    SessionLocal.commit()
    return ok(asst.status(hh))


@bp.post("/chat")
def chat():
    msgs = body().get("messages")
    if not isinstance(msgs, list):
        raise ApiError("'messages' debe ser una lista de {role, content}")
    try:
        return ok(asst.chat(g.user, msgs))
    except asst.AssistantError as e:
        return err(str(e), 400)

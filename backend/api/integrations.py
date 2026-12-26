"""Integrations API (G3 bank aggregation, G4 exchanges, G5 manual sync triggers)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from flask import Blueprint, g, redirect, request
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import select

from api.common import body, err, ok, owned, to_dict
from config import Config
from db import SessionLocal
from models import Account, BankConnection, ExchangeConnection
from security.auth import audit
from services import integrations as integ

bp = Blueprint("integrations", __name__, url_prefix="/api")


def _signer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(Config.SECRET_KEY, salt="bank-state")


@bp.get("/banking/providers")
def bank_providers():
    return ok(integ.providers_status())


@bp.get("/banking/institutions")
def institutions():
    try:
        p = integ.provider(request.args.get("provider", "enable_banking"))
        return ok(p.institutions(request.args.get("country", "ES")))
    except integ.IntegrationError as e:
        return err(str(e), 400)


@bp.get("/banking/connections")
def connections():
    rows = SessionLocal.execute(select(BankConnection).where(BankConnection.household_id == g.household_id)).scalars()
    return ok([to_dict(c) for c in rows])


@bp.post("/banking/connect")
def connect():
    d = body()
    prov = d.get("provider", "enable_banking")
    conn = BankConnection(household_id=g.household_id, provider=prov, institution_id=d["institution_id"],
                          institution_name=d.get("institution_name"), status="pending", account_map={})
    SessionLocal.add(conn)
    SessionLocal.flush()
    state = _signer().dumps({"cid": conn.id, "hh": g.household_id})
    try:
        if prov == "enable_banking":
            url = integ.EnableBanking().start(d["institution_id"], d.get("country", "ES"), state)
        else:
            redirect_url = (Config.ENABLE_BANKING_REDIRECT_URL or request.host_url.rstrip("/") + "/api/banking/callback")
            rid, url = integ.GoCardless().start(d["institution_id"], f"{redirect_url}?state={state}", state[:90])
            conn.external_id = rid
    except integ.IntegrationError as e:
        SessionLocal.rollback()
        return err(str(e))
    SessionLocal.commit()
    return ok({"connection_id": conn.id, "url": url})


@bp.get("/banking/callback")
def callback():
    """Public endpoint: bank redirects here. The signed `state` identifies the connection."""
    front = (Config.CORS_ORIGINS[0] if Config.CORS_ORIGINS else "/").rstrip("/")
    try:
        data = _signer().loads(request.args.get("state", ""), max_age=3600)
    except BadSignature:
        return redirect(f"{front}/integrations?bank=error")
    conn = SessionLocal.get(BankConnection, data["cid"])
    if not conn or conn.household_id != data["hh"]:
        return redirect(f"{front}/integrations?bank=error")
    try:
        if conn.provider == "enable_banking":
            sess = integ.EnableBanking().complete(request.args["code"])
            conn.external_id = sess.get("session_id")
            conn.account_map = {a["uid"]: None for a in sess.get("accounts", [])}
            conn.secret_state = json.dumps({a["uid"]: (a.get("account_id") or {}).get("iban") for a in sess.get("accounts", [])})
            if sess.get("access", {}).get("valid_until"):
                conn.valid_until = datetime.fromisoformat(sess["access"]["valid_until"].replace("Z", "+00:00")).replace(tzinfo=None)
        else:
            conn.account_map = {a: None for a in integ.GoCardless().accounts(conn.external_id)}
        conn.status = "linked"
    except (integ.IntegrationError, KeyError) as e:
        conn.status, conn.last_error = "error", str(e)
    SessionLocal.commit()
    return redirect(f"{front}/integrations?bank={conn.status}&cid={conn.id}")


@bp.put("/banking/connections/<int:cid>")
def map_accounts(cid: int):
    conn = owned(BankConnection, cid)
    mapping = body().get("account_map") or {}
    for ext, local in mapping.items():
        if local:
            owned(Account, local)
    conn.account_map = {**(conn.account_map or {}), **mapping}
    SessionLocal.commit()
    return ok(to_dict(conn))


@bp.post("/banking/connections/<int:cid>/sync")
def sync_bank(cid: int):
    conn = owned(BankConnection, cid)
    try:
        return ok(integ.sync_bank(conn))
    except (integ.IntegrationError, OSError) as e:
        conn.last_error = str(e)
        SessionLocal.commit()
        return err(str(e), 502)


@bp.delete("/banking/connections/<int:cid>")
def del_bank(cid: int):
    SessionLocal.delete(owned(BankConnection, cid))
    SessionLocal.commit()
    return ok({"deleted": cid})


# ── exchanges ────────────────────────────────────────────────────────────────

@bp.get("/exchanges")
def exchanges():
    rows = SessionLocal.execute(select(ExchangeConnection).where(ExchangeConnection.household_id == g.household_id)).scalars()
    return ok({"supported": integ.SUPPORTED_EXCHANGES, "connections": [to_dict(c) for c in rows]})


@bp.post("/exchanges")
def add_exchange():
    d = body()
    acc = owned(Account, d.get("account_id"))
    if d.get("exchange") not in integ.SUPPORTED_EXCHANGES:
        return err("Exchange no soportado")
    if not d.get("api_key") or not d.get("api_secret"):
        return err("Faltan las claves API (usa claves de SOLO LECTURA)")
    c = ExchangeConnection(household_id=g.household_id, exchange=d["exchange"], account_id=acc.id,
                           api_key=d["api_key"], api_secret=d["api_secret"], passphrase=d.get("passphrase") or None)
    SessionLocal.add(c)
    SessionLocal.flush()
    try:
        info = integ.test_exchange(c)
    except Exception as e:  # ccxt raises many exception types
        SessionLocal.rollback()
        return err(f"No se pudo conectar: {e}")
    audit("exchange_connected", "exchange_connection", c.id, {"exchange": c.exchange})
    SessionLocal.commit()
    return ok({**to_dict(c), "test": info}, 201)


@bp.post("/exchanges/<int:cid>/sync")
def sync_exchange(cid: int):
    c = owned(ExchangeConnection, cid)
    try:
        return ok(integ.sync_exchange(c))
    except Exception as e:
        SessionLocal.rollback()
        c = owned(ExchangeConnection, cid)
        c.last_error = str(e)
        SessionLocal.commit()
        return err(f"Error de sincronización: {e}", 502)


@bp.delete("/exchanges/<int:cid>")
def del_exchange(cid: int):
    SessionLocal.delete(owned(ExchangeConnection, cid))
    SessionLocal.commit()
    return ok({"deleted": cid})


@bp.post("/sync/prices")
def sync_prices():
    """G5 manual trigger: refresh quotes, history and snapshots for this household."""
    from services.snapshots import ensure_fresh
    from services.valuation import Book
    from services import prices
    book = Book(SessionLocal, g.household_id)
    out = {}
    for sym, src in book.market_symbols():
        q = prices.get_quote(sym, src, max_age=timedelta(seconds=0))
        out[sym] = {"price": q["price"] if q else None, "stale": q["stale"] if q else True}
    ensure_fresh(g.household_id)
    return ok(out)

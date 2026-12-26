"""Auth & household API (J1, J3): register, login + TOTP, profile, members, sessions."""

from __future__ import annotations

from decimal import Decimal

import segno
from flask import Blueprint, g, request
from sqlalchemy import func, select

from api.common import ApiError, body, err, ok, to_dict
from config import Config
from db import SessionLocal
from models import Household, User
from security.auth import (audit, hash_password, is_locked, issue_token, new_totp_secret,
                           register_failed_login, register_successful_login, require_role, totp_uri,
                           validate_password_strength, verify_password, verify_totp)
from services.seed import seed_household_defaults

bp = Blueprint("auth", __name__, url_prefix="/api/auth")
VALID_RESIDENCES = {"ES-common", "ES-AN", "ES-AR", "ES-AS", "ES-IB", "ES-CN", "ES-CB", "ES-CL", "ES-CM", "ES-CT",
                    "ES-EX", "ES-GA", "ES-MD", "ES-MC", "ES-RI", "ES-VC", "ES-CE", "ES-ML", "ES-NA", "ES-PV",
                    "ES-BI", "ES-SS", "ES-VI", "non-resident"}


def user_public(u: User) -> dict:
    d = to_dict(u, exclude={"failed_logins", "locked_until", "token_version"})
    d["household"] = {"id": u.household.id, "name": u.household.name, "base_currency": u.household.base_currency}
    return d


@bp.get("/status")
def status():
    n = SessionLocal.execute(select(func.count(User.id))).scalar() or 0
    return ok({"has_users": n > 0, "registration_open": Config.ALLOW_REGISTRATION or n == 0})


@bp.post("/register")
def register():
    data = body()
    n_users = SessionLocal.execute(select(func.count(User.id))).scalar() or 0
    if n_users > 0 and not Config.ALLOW_REGISTRATION:
        return err("El registro está cerrado. Pide a un titular del hogar que te añada.", 403)
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    if "@" not in email or len(email) > 255:
        return err("Email no válido")
    problem = validate_password_strength(password)
    if problem:
        return err(problem)
    if SessionLocal.execute(select(User).where(User.email == email)).scalar():
        return err("Ya existe una cuenta con ese email", 409)
    hh = Household(name=data.get("household_name") or "Mi patrimonio",
                   base_currency=(data.get("base_currency") or Config.BASE_CURRENCY).upper(), settings={})
    SessionLocal.add(hh)
    SessionLocal.flush()
    u = User(household_id=hh.id, email=email, password_hash=hash_password(password),
             display_name=(data.get("display_name") or email.split("@")[0])[:120], role="owner",
             locale=data.get("locale") or "es", settings={})
    SessionLocal.add(u)
    SessionLocal.flush()
    seed_household_defaults(SessionLocal, hh.id)
    audit("register", "user", u.id, user=u)
    SessionLocal.commit()
    return ok({"token": issue_token(u), "user": user_public(u)}, 201)


@bp.post("/login")
def login():
    data = body()
    email = (data.get("email") or "").strip().lower()
    u = SessionLocal.execute(select(User).where(User.email == email)).scalar()
    if u is None:
        verify_password(hash_password("timing-equaliser"), data.get("password") or "")
        return err("Credenciales incorrectas", 401)
    if is_locked(u):
        return err("Cuenta bloqueada temporalmente por intentos fallidos. Inténtalo en 15 minutos.", 423)
    if not verify_password(u.password_hash, data.get("password") or ""):
        register_failed_login(u)
        audit("login_failed", "user", u.id, user=u)
        SessionLocal.commit()
        return err("Credenciales incorrectas", 401)
    if u.totp_enabled:
        code = data.get("totp")
        if not code:
            return ok({"totp_required": True})
        if not verify_totp(u.totp_secret, code):
            register_failed_login(u)
            SessionLocal.commit()
            return err("Código 2FA incorrecto", 401)
    register_successful_login(u)
    audit("login", "user", u.id, user=u)
    SessionLocal.commit()
    return ok({"token": issue_token(u), "user": user_public(u)})


@bp.get("/me")
def me():
    return ok(user_public(g.user))


@bp.put("/me")
def update_me():
    data = body()
    u: User = g.user
    if "display_name" in data:
        u.display_name = str(data["display_name"])[:120]
    if "locale" in data and data["locale"] in ("es", "en"):
        u.locale = data["locale"]
    if "tax_residence" in data:
        if data["tax_residence"] not in VALID_RESIDENCES:
            return err("Residencia fiscal no válida")
        u.tax_residence = data["tax_residence"]
    if "settings" in data and isinstance(data["settings"], dict):
        allowed = {"telegram_chat_id", "notify_email", "weekly_summary", "monthly_summary", "privacy_default",
                   "default_view", "theme", "dashboard_widgets"}
        s = dict(u.settings or {})
        s.update({k: v for k, v in data["settings"].items() if k in allowed})
        u.settings = s
    SessionLocal.commit()
    return ok(user_public(u))


@bp.post("/password")
def change_password():
    data = body()
    u: User = g.user
    if not verify_password(u.password_hash, data.get("current_password") or ""):
        return err("La contraseña actual no es correcta", 400)
    problem = validate_password_strength(data.get("new_password") or "")
    if problem:
        return err(problem)
    u.password_hash = hash_password(data["new_password"])
    u.token_version += 1
    audit("password_changed", "user", u.id)
    SessionLocal.commit()
    return ok({"token": issue_token(u)})


@bp.post("/logout-all")
def logout_all():
    g.user.token_version += 1
    SessionLocal.commit()
    return ok({"logged_out": True})


@bp.post("/2fa/setup")
def totp_setup():
    u: User = g.user
    secret = new_totp_secret()
    s = dict(u.settings or {})
    from security.crypto import encrypt
    s["pending_totp"] = encrypt(secret)
    u.settings = s
    SessionLocal.commit()
    uri = totp_uri(u, secret)
    svg = segno.make(uri, error="m").svg_inline(scale=5, dark="#111827")
    return ok({"secret": secret, "otpauth_uri": uri, "qr_svg": svg})


@bp.post("/2fa/enable")
def totp_enable():
    u: User = g.user
    pending = (u.settings or {}).get("pending_totp")
    if not pending:
        return err("Primero inicia la configuración 2FA")
    from security.crypto import decrypt
    secret = decrypt(pending)
    if not verify_totp(secret, body().get("code")):
        return err("Código incorrecto")
    u.totp_secret, u.totp_enabled = secret, True
    s = dict(u.settings or {})
    s.pop("pending_totp", None)
    u.settings = s
    u.token_version += 1
    audit("2fa_enabled", "user", u.id)
    SessionLocal.commit()
    return ok({"enabled": True, "token": issue_token(u)})


@bp.post("/2fa/disable")
def totp_disable():
    u: User = g.user
    data = body()
    if not verify_password(u.password_hash, data.get("password") or "") or not verify_totp(u.totp_secret, data.get("code")):
        return err("Contraseña o código incorrectos", 400)
    u.totp_secret, u.totp_enabled = None, False
    audit("2fa_disabled", "user", u.id)
    SessionLocal.commit()
    return ok({"enabled": False})


# ── Household / members (J3) ─────────────────────────────────────────────────

@bp.get("/household")
def household():
    hh: Household = g.user.household
    members = [{"id": m.id, "email": m.email, "display_name": m.display_name, "role": m.role,
                "tax_residence": m.tax_residence, "totp_enabled": m.totp_enabled} for m in hh.users]
    return ok({"id": hh.id, "name": hh.name, "base_currency": hh.base_currency, "members": members,
               "settings": {k: v for k, v in (hh.settings or {}).items() if not k.startswith("snapshots_")}})


@bp.put("/household")
@require_role("owner")
def update_household():
    data = body()
    hh: Household = g.user.household
    if "name" in data:
        hh.name = str(data["name"])[:120]
    if "base_currency" in data:
        from services import fx
        ccy = str(data["base_currency"]).upper()
        if ccy != "EUR" and ccy not in fx.rates_table():
            return err("Divisa base no soportada")
        hh.base_currency = ccy
        from services.snapshots import mark_dirty
        from datetime import date
        mark_dirty(hh.id, date(1970, 1, 1))
    SessionLocal.commit()
    return household()


@bp.post("/household/members")
@require_role("owner")
def add_member():
    data = body()
    email = (data.get("email") or "").strip().lower()
    role = data.get("role", "member")
    if role not in ("owner", "member", "viewer"):
        return err("Rol no válido")
    problem = validate_password_strength(data.get("password") or "")
    if problem:
        return err(problem)
    if SessionLocal.execute(select(User).where(User.email == email)).scalar():
        return err("Ya existe una cuenta con ese email", 409)
    u = User(household_id=g.household_id, email=email, password_hash=hash_password(data["password"]),
             display_name=(data.get("display_name") or email.split("@")[0])[:120], role=role, settings={})
    SessionLocal.add(u)
    audit("member_added", "user", None, {"email": email, "role": role})
    SessionLocal.commit()
    return ok({"id": u.id, "email": u.email, "role": u.role}, 201)


@bp.put("/household/members/<int:user_id>")
@require_role("owner")
def update_member(user_id: int):
    u = SessionLocal.get(User, user_id)
    if not u or u.household_id != g.household_id:
        raise ApiError("No encontrado", 404)
    data = body()
    if "role" in data:
        if data["role"] not in ("owner", "member", "viewer"):
            return err("Rol no válido")
        owners = [m for m in g.user.household.users if m.role == "owner"]
        if u.role == "owner" and data["role"] != "owner" and len(owners) == 1:
            return err("Debe quedar al menos un titular (owner)")
        u.role = data["role"]
    if "tax_residence" in data and data["tax_residence"] in VALID_RESIDENCES:
        u.tax_residence = data["tax_residence"]
    SessionLocal.commit()
    return ok({"id": u.id, "role": u.role})


@bp.delete("/household/members/<int:user_id>")
@require_role("owner")
def remove_member(user_id: int):
    if user_id == g.user.id:
        return err("No puedes eliminarte a ti mismo")
    u = SessionLocal.get(User, user_id)
    if not u or u.household_id != g.household_id:
        raise ApiError("No encontrado", 404)
    SessionLocal.delete(u)
    audit("member_removed", "user", user_id)
    SessionLocal.commit()
    return ok({"deleted": user_id})


@bp.get("/audit")
@require_role("owner")
def audit_log():
    from models import AuditLog
    rows = SessionLocal.execute(select(AuditLog).where(AuditLog.household_id == g.household_id)
                                .order_by(AuditLog.at.desc()).limit(int(request.args.get("limit", 100)))).scalars()
    return ok([to_dict(r) for r in rows])

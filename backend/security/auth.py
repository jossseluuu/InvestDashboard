"""Authentication: password hashing, signed bearer tokens, TOTP 2FA and deny-by-default guard.

Every /api/* request requires a valid token except the explicit PUBLIC_PATHS allowlist.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import wraps
from typing import Callable

import pyotp
from flask import g, jsonify, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from db import SessionLocal
from models import AuditLog, User

PUBLIC_PATHS = {
    "/api/health",
    "/api/auth/login",
    "/api/auth/register",
    "/api/auth/status",
    "/api/banking/callback",
}

MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15
MIN_PASSWORD_LEN = 10


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(Config.SECRET_KEY, salt="investdashboard-auth-v2")


def hash_password(password: str) -> str:
    return generate_password_hash(password, method="scrypt")


def verify_password(hash_: str, password: str) -> bool:
    try:
        return check_password_hash(hash_, password)
    except ValueError:
        return False


def validate_password_strength(password: str) -> str | None:
    if len(password) < MIN_PASSWORD_LEN:
        return f"La contraseña debe tener al menos {MIN_PASSWORD_LEN} caracteres"
    classes = sum([any(c.islower() for c in password), any(c.isupper() for c in password),
                   any(c.isdigit() for c in password), any(not c.isalnum() for c in password)])
    if classes < 3:
        return "La contraseña debe combinar al menos 3 de: minúsculas, mayúsculas, números, símbolos"
    return None


def issue_token(user: User) -> str:
    return _serializer().dumps({"uid": user.id, "v": user.token_version})


def resolve_token(token: str) -> User | None:
    try:
        data = _serializer().loads(token, max_age=Config.TOKEN_TTL_SECONDS)
    except (BadSignature, SignatureExpired):
        return None
    user = SessionLocal.get(User, data.get("uid"))
    if not user or user.token_version != data.get("v"):
        return None
    return user


# ── TOTP ─────────────────────────────────────────────────────────────────────

def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(user: User, secret: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="InvestDashboard")


def verify_totp(secret: str | None, code: str | None) -> bool:
    if not secret or not code:
        return False
    return pyotp.TOTP(secret).verify(str(code).strip().replace(" ", ""), valid_window=1)


# ── Lockout ──────────────────────────────────────────────────────────────────

def is_locked(user: User) -> bool:
    return bool(user.locked_until and user.locked_until > datetime.utcnow())


def register_failed_login(user: User) -> None:
    user.failed_logins = (user.failed_logins or 0) + 1
    if user.failed_logins >= MAX_FAILED_LOGINS:
        user.locked_until = datetime.utcnow() + timedelta(minutes=LOCKOUT_MINUTES)
        user.failed_logins = 0


def register_successful_login(user: User) -> None:
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = datetime.utcnow()


def audit(action: str, entity: str | None = None, entity_id: int | None = None,
          details: dict | None = None, user: User | None = None) -> None:
    u = user or getattr(g, "user", None)
    SessionLocal.add(AuditLog(
        household_id=u.household_id if u else None, user_id=u.id if u else None, action=action,
        entity=entity, entity_id=entity_id, ip=request.remote_addr if request else None, details=details,
    ))


# ── Request guard ────────────────────────────────────────────────────────────

def auth_guard():
    """Flask before_request hook: deny by default for /api/*."""
    if request.method == "OPTIONS" or not request.path.startswith("/api/"):
        return None
    if request.path in PUBLIC_PATHS:
        return None
    header = request.headers.get("Authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else None
    user = resolve_token(token) if token else None
    if not user:
        return jsonify({"ok": False, "data": None, "error": "No autenticado"}), 401
    g.user = user
    g.household_id = user.household_id
    if user.role == "viewer" and request.method not in ("GET", "HEAD"):
        if not request.path.startswith(("/api/auth/", "/api/assistant/")):
            return jsonify({"ok": False, "data": None, "error": "Permiso de solo lectura"}), 403
    return None


def require_role(*roles: str) -> Callable:
    def deco(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*a, **kw):
            if g.user.role not in roles:
                return jsonify({"ok": False, "data": None, "error": "Permiso insuficiente"}), 403
            return fn(*a, **kw)
        return wrapper
    return deco

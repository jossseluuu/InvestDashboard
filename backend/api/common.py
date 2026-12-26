"""Shared API helpers: response envelope, household scoping, parsing, serialisation."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Type, TypeVar

from flask import g, jsonify, request
from sqlalchemy import inspect

from db import SessionLocal
from services.valuation import jsonable

T = TypeVar("T")


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def ok(data: Any = None, status: int = 200):
    return jsonify({"ok": True, "data": jsonable(data), "error": None}), status


def err(message: str, status: int = 400):
    return jsonify({"ok": False, "data": None, "error": message}), status


def body() -> dict:
    return request.get_json(silent=True) or {}


def owned(model: Type[T], obj_id: int | None, required: bool = True) -> T | None:
    """Fetch an object that belongs to the current household (404 otherwise)."""
    if obj_id in (None, ""):
        if required:
            raise ApiError("Identificador requerido", 400)
        return None
    try:
        obj = SessionLocal.get(model, int(obj_id))
    except (TypeError, ValueError):
        raise ApiError("Identificador no válido", 400)
    if obj is None or getattr(obj, "household_id", None) != g.household_id:
        raise ApiError("No encontrado", 404)
    return obj


SECRET_FIELDS = {"password_hash", "totp_secret", "api_key", "api_secret", "passphrase", "secret_state", "iban"}


def to_dict(obj: Any, exclude: set[str] | None = None) -> dict:
    exclude = (exclude or set()) | SECRET_FIELDS
    out = {}
    for attr in inspect(obj).mapper.column_attrs:
        if attr.key not in exclude:
            out[attr.key] = getattr(obj, attr.key)
    return jsonable(out)


def parse_date(value: Any, field: str = "date", required: bool = True) -> date | None:
    if value in (None, ""):
        if required:
            raise ApiError(f"Falta la fecha '{field}'")
        return None
    if isinstance(value, date):
        return value
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    raise ApiError(f"Fecha no válida en '{field}': {value}")


def parse_dec(value: Any, field: str, required: bool = False, positive: bool = False) -> Decimal | None:
    if value in (None, ""):
        if required:
            raise ApiError(f"Falta el campo '{field}'")
        return None
    try:
        s = str(value).strip().replace(" ", "")
        if "," in s and "." not in s:
            s = s.replace(",", ".")
        d = Decimal(s)
    except (InvalidOperation, ValueError):
        raise ApiError(f"Número no válido en '{field}': {value}")
    if not d.is_finite():
        raise ApiError(f"Número no válido en '{field}'")
    if positive and d < 0:
        raise ApiError(f"'{field}' no puede ser negativo")
    return d


def mask_iban(iban: str | None) -> str | None:
    if not iban:
        return None
    s = iban.replace(" ", "")
    return f"{s[:4]} •••• {s[-4:]}" if len(s) > 8 else "••••"

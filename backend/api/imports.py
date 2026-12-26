"""Imports API (G1, G2, G6): formats, column sniffing, preview, apply, undo, backups, v1 migration."""

from __future__ import annotations

import json
import tempfile
from datetime import datetime
from pathlib import Path

from flask import Blueprint, Response, g, request
from sqlalchemy import select

from api.common import err, ok, owned, to_dict
from config import Config
from db import SessionLocal, json_default
from models import Account, ImportBatch
from security.auth import audit, require_role
from services import importers as imp

bp = Blueprint("imports", __name__, url_prefix="/api/imports")


def _file() -> tuple[bytes, str]:
    f = request.files.get("file")
    if f is None or not f.filename:
        raise imp.ImportFormatError("Adjunta un archivo")
    return f.read(), f.filename


def _mapping() -> dict:
    raw = request.form.get("mapping")
    return json.loads(raw) if raw else {}


@bp.get("/formats")
def formats():
    return ok(imp.FORMATS)


@bp.post("/columns")
def columns():
    try:
        raw, name = _file()
        return ok(imp.columns(raw, name))
    except imp.ImportFormatError as e:
        return err(str(e))


@bp.post("/preview")
def preview():
    acc = owned(Account, request.form.get("account_id"))
    try:
        raw, name = _file()
        rows, warnings = imp.parse(raw, name, request.form.get("format", "generic"), _mapping())
    except (imp.ImportFormatError, ValueError, KeyError) as e:
        return err(f"No se pudo leer el archivo: {e}")
    res = imp.preview(g.household_id, acc.id, rows)
    res["warnings"] = warnings
    res["format"] = imp.FORMATS.get(request.form.get("format", "generic"))
    return ok(res)


@bp.post("/apply")
def apply():
    acc = owned(Account, request.form.get("account_id"))
    fmt = request.form.get("format", "generic")
    try:
        raw, name = _file()
        rows, _ = imp.parse(raw, name, fmt, _mapping())
    except (imp.ImportFormatError, ValueError, KeyError) as e:
        return err(f"No se pudo leer el archivo: {e}")
    selected = request.form.get("selected")
    sel = set(json.loads(selected)) if selected else None
    batch = imp.apply(g.household_id, acc.id, rows, fmt, name, request.form.get("skip_duplicates", "1") == "1", sel)
    audit("import_applied", "import_batch", batch.id, {"format": fmt, "created": batch.created_count})
    SessionLocal.commit()
    return ok(to_dict(batch), 201)


@bp.get("/batches")
def batches():
    rows = SessionLocal.execute(select(ImportBatch).where(ImportBatch.household_id == g.household_id)
                                .order_by(ImportBatch.created_at.desc()).limit(100)).scalars()
    return ok([to_dict(b) for b in rows])


@bp.post("/batches/<int:bid>/undo")
def undo(bid: int):
    b = owned(ImportBatch, bid)
    if b.status == "undone":
        return err("Esta importación ya se deshizo")
    n = imp.undo(b)
    audit("import_undone", "import_batch", bid, {"deleted": n})
    SessionLocal.commit()
    return ok({"deleted": n})


@bp.get("/backup")
@require_role("owner")
def backup():
    data = imp.export_backup(g.household_id)
    audit("backup_exported", "household", g.household_id)
    SessionLocal.commit()
    body = json.dumps(data, default=json_default, ensure_ascii=False, indent=1)
    fname = f"investdashboard_backup_{datetime.utcnow():%Y%m%d_%H%M}.json"
    return Response(body, mimetype="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@bp.post("/restore")
@require_role("owner")
def restore():
    try:
        raw, _ = _file()
        data = json.loads(raw.decode("utf-8"))
    except (imp.ImportFormatError, ValueError) as e:
        return err(f"Copia no válida: {e}")
    # map backup users by email to current household members; unknown → current user
    members = {u.email: u.id for u in g.user.household.users}
    umap = {int(u["id"]): members.get(u["email"], g.user.id) for u in data.get("users", [])}
    try:
        counts = imp.restore_backup(g.household_id, data, umap)
    except imp.ImportFormatError as e:
        return err(str(e), 409)
    audit("backup_restored", "household", g.household_id, counts)
    SessionLocal.commit()
    return ok(counts)


@bp.post("/migrate-v1")
@require_role("owner")
def migrate_v1():
    """Migrate a v1 SQLite file: uploaded, or the configured legacy DATABASE_PATH."""
    f = request.files.get("file")
    tmp_path = None
    try:
        if f:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".db") as tmp:
                tmp.write(f.read())
                tmp_path = path = tmp.name
        else:
            path = str(Path(Config.LEGACY_DATABASE_PATH))
            if not Path(path).exists():
                return err("No se encontró la base de datos v1. Súbela como archivo.", 404)
        res = imp.migrate_v1(g.household_id, g.user.id, path, source_name=(f.filename if f else Path(path).name))
    except imp.ImportFormatError as e:
        return err(str(e))
    finally:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)
    audit("v1_migrated", "account", res["account_id"], res)
    SessionLocal.commit()
    return ok(res, 201)

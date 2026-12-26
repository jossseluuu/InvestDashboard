"""Ledger API: accounts, assets, transactions, valuations, documents (A1, A2, B*, D docs)."""

from __future__ import annotations

import hashlib
import mimetypes
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

from flask import Blueprint, Response, g, request
from sqlalchemy import and_, func, or_, select

from api.common import ApiError, body, err, mask_iban, ok, owned, parse_date, parse_dec, to_dict
from config import Config
from db import SessionLocal
from domain.money import D, ZERO
from models import (ACCOUNT_TYPES, ASSET_KINDS, TX_TYPES, Account, AccountOwner, Asset, Document, Transaction,
                    User, Valuation)
from security.auth import audit
from security.crypto import decrypt_bytes, encrypt_bytes
from services.snapshots import mark_dirty
from services.valuation import Book

bp = Blueprint("ledger", __name__, url_prefix="/api")

ASSET_FIELDS = ("name", "symbol", "isin", "currency", "price_source", "params", "country", "region", "sector",
                "risk_level", "liquidity", "ter", "listed", "transfer_eligible", "notes", "archived", "asset_class",
                "needs_review")
PRICE_SOURCES = ("yfinance", "ft", "coingecko", "metal", "manual", "none")
DOC_CATEGORIES = ("tax_certificate", "aeat", "statement", "contract", "receipt", "deed", "insurance_policy",
                  "pension_certificate", "withholding", "declaration", "other")


# ── Accounts ─────────────────────────────────────────────────────────────────

def _account_out(a: Account, values: dict | None = None) -> dict:
    d = to_dict(a)
    d["iban_masked"] = mask_iban(a.iban)
    d["owners"] = [{"user_id": o.user_id, "share": o.share} for o in a.owners]
    if values is not None:
        d.update(values.get(a.id, {"value_base": 0, "cash": {}, "assets_count": 0}))
    return d


def _account_values(book: Book) -> dict:
    s = book.holdings()
    out: dict[int, dict] = {}
    for r in s["assets"]:
        o = out.setdefault(r["account_id"], {"value_base": ZERO, "cash": {}, "assets_count": 0})
        o["value_base"] += r["value_base"]
        if not r["closed"]:
            o["assets_count"] += 1
    for c in s["cash"]:
        o = out.setdefault(c["account_id"], {"value_base": ZERO, "cash": {}, "assets_count": 0})
        o["value_base"] += c["value_base"]
        o["cash"][c["currency"]] = c["balance"]
    return out


@bp.get("/accounts")
def list_accounts():
    accs = SessionLocal.execute(select(Account).where(Account.household_id == g.household_id)
                                .order_by(Account.archived, Account.type, Account.name)).scalars().all()
    values = _account_values(Book(SessionLocal, g.household_id)) if request.args.get("values", "1") == "1" else None
    return ok([_account_out(a, values) for a in accs])


def _apply_owners(acc: Account, owners: list | None) -> None:
    members = {u.id for u in g.user.household.users}
    if not owners:
        owners = [{"user_id": g.user.id, "share": 1}]
    total = sum((D(o.get("share", 0)) for o in owners), ZERO)
    if total <= ZERO or total > D("1.0001"):
        raise ApiError("La suma de porcentajes de titularidad debe estar entre 0 y 100 %")
    acc.owners.clear()
    SessionLocal.flush()
    for o in owners:
        uid = int(o["user_id"])
        if uid not in members:
            raise ApiError("Titular no pertenece al hogar")
        acc.owners.append(AccountOwner(user_id=uid, share=D(o.get("share", 1))))


@bp.post("/accounts")
def create_account():
    data = body()
    if data.get("type") not in ACCOUNT_TYPES:
        return err(f"Tipo de cuenta no válido. Opciones: {', '.join(ACCOUNT_TYPES)}")
    if not (data.get("name") or "").strip():
        return err("El nombre es obligatorio")
    acc = Account(household_id=g.household_id, name=data["name"].strip()[:120], type=data["type"],
                  institution=(data.get("institution") or None), currency=(data.get("currency") or "EUR").upper(),
                  country=(data.get("country") or "ES").upper()[:2], iban=data.get("iban") or None,
                  track_cash=bool(data.get("track_cash", data["type"] not in ("pension", "real_estate", "loan",
                                                                                "insurance", "crypto_wallet"))),
                  params=data.get("params") or {}, color=data.get("color"),
                  opened_at=parse_date(data.get("opened_at"), "opened_at", False), notes=data.get("notes"))
    SessionLocal.add(acc)
    SessionLocal.flush()
    _apply_owners(acc, data.get("owners"))
    ob = parse_dec(data.get("opening_balance"), "opening_balance")
    if ob:
        d = parse_date(data.get("opening_date") or date.today().isoformat(), "opening_date")
        SessionLocal.add(Transaction(household_id=g.household_id, account_id=acc.id, date=d, type="opening_balance",
                                     amount=ob, currency=acc.currency, description="Saldo inicial"))
        mark_dirty(g.household_id, d)
    audit("account_created", "account", acc.id)
    SessionLocal.commit()
    return ok(_account_out(acc), 201)


@bp.get("/accounts/<int:account_id>")
def get_account(account_id: int):
    acc = owned(Account, account_id)
    book = Book(SessionLocal, g.household_id)
    out = _account_out(acc, _account_values(book))
    h = book.holdings()
    out["holdings"] = [r for r in h["assets"] if r["account_id"] == acc.id]
    out["cash_rows"] = [c for c in h["cash"] if c["account_id"] == acc.id]
    return ok(out)


@bp.put("/accounts/<int:account_id>")
def update_account(account_id: int):
    acc = owned(Account, account_id)
    data = body()
    for k in ("name", "institution", "color", "notes", "external_ref"):
        if k in data:
            setattr(acc, k, data[k])
    if "type" in data:
        if data["type"] not in ACCOUNT_TYPES:
            return err("Tipo no válido")
        acc.type = data["type"]
    if "currency" in data:
        acc.currency = str(data["currency"]).upper()[:3]
    if "country" in data:
        acc.country = str(data["country"]).upper()[:2]
    if "iban" in data:
        acc.iban = data["iban"] or None
    if "track_cash" in data:
        acc.track_cash = bool(data["track_cash"])
        mark_dirty(g.household_id, date(1970, 1, 1))
    if "params" in data and isinstance(data["params"], dict):
        acc.params = {**(acc.params or {}), **data["params"]}
    if "archived" in data:
        acc.archived = bool(data["archived"])
    for k in ("opened_at", "closed_at"):
        if k in data:
            setattr(acc, k, parse_date(data[k], k, False))
    if "owners" in data:
        _apply_owners(acc, data["owners"])
    SessionLocal.commit()
    return ok(_account_out(acc))


@bp.delete("/accounts/<int:account_id>")
def delete_account(account_id: int):
    acc = owned(Account, account_id)
    n = SessionLocal.execute(select(func.count(Transaction.id)).where(Transaction.account_id == acc.id)).scalar()
    if n and request.args.get("force") != "1":
        return err(f"La cuenta tiene {n} movimientos. Archívala o confirma el borrado con force=1.", 409)
    SessionLocal.delete(acc)
    mark_dirty(g.household_id, date(1970, 1, 1))
    audit("account_deleted", "account", account_id)
    SessionLocal.commit()
    return ok({"deleted": account_id})


# ── Assets ───────────────────────────────────────────────────────────────────

def _asset_out(a: Asset) -> dict:
    d = to_dict(a)
    d["valuation_method"] = a.valuation_method
    d["account_name"] = a.account.name if a.account else None
    return d


def _apply_asset_fields(a: Asset, data: dict) -> None:
    for k in ASSET_FIELDS:
        if k not in data:
            continue
        v = data[k]
        if k == "currency":
            v = str(v or "EUR").upper()[:3]
        elif k == "price_source":
            if v not in PRICE_SOURCES:
                raise ApiError(f"Fuente de precio no válida: {v}")
        elif k == "symbol":
            v = (str(v).strip() or None) if v else None
        elif k == "isin":
            v = (str(v).strip().upper() or None) if v else None
            if v and len(v) != 12:
                raise ApiError("El ISIN debe tener 12 caracteres")
        elif k == "ter":
            v = parse_dec(v, "ter")
        elif k == "risk_level":
            v = int(v) if v not in (None, "") else None
            if v is not None and not 1 <= v <= 7:
                raise ApiError("Nivel de riesgo entre 1 y 7")
        elif k == "params":
            v = {**(a.params or {}), **(v or {})}
        elif k == "country":
            v = str(v).upper()[:2] if v else None
        setattr(a, k, v)


@bp.get("/assets")
def list_assets():
    q = select(Asset).where(Asset.household_id == g.household_id)
    if request.args.get("account_id"):
        q = q.where(Asset.account_id == int(request.args["account_id"]))
    if request.args.get("kind"):
        q = q.where(Asset.kind.in_(request.args["kind"].split(",")))
    if request.args.get("archived") != "1":
        q = q.where(Asset.archived.is_(False))
    return ok([_asset_out(a) for a in SessionLocal.execute(q.order_by(Asset.name)).scalars()])


@bp.post("/assets")
def create_asset():
    data = body()
    acc = owned(Account, data.get("account_id"))
    kind = data.get("kind")
    if kind not in ASSET_KINDS:
        return err(f"Tipo de activo no válido. Opciones: {', '.join(ASSET_KINDS)}")
    if not (data.get("name") or "").strip():
        return err("El nombre es obligatorio")
    default_class = ASSET_KINDS[kind][0]
    a = Asset(household_id=g.household_id, account_id=acc.id, kind=kind, asset_class=default_class,
              name=data["name"].strip()[:200], currency=(data.get("currency") or acc.currency).upper(),
              price_source="yfinance" if data.get("symbol") and ASSET_KINDS[kind][1] == "market" else "manual",
              params={}, listed=kind not in ("fund", "pension", "private_equity", "p2p"),
              transfer_eligible=kind in ("fund", "money_market_fund", "bond_fund"))
    _apply_asset_fields(a, data)
    if a.liquidity is None or "liquidity" not in data:
        from services.valuation import LIQUIDITY_DEFAULT
        a.liquidity = data.get("liquidity") or LIQUIDITY_DEFAULT.get(a.asset_class, "days")
    SessionLocal.add(a)
    SessionLocal.flush()
    initial = data.get("initial")
    if initial:
        _create_initial_tx(a, acc, initial)
    if data.get("valuation"):
        v = data["valuation"]
        SessionLocal.add(Valuation(asset_id=a.id, date=parse_date(v.get("date") or date.today().isoformat()),
                                   value=parse_dec(v.get("value"), "valuation.value", True), source="manual",
                                   is_unit_price=bool(v.get("is_unit_price", False))))
        mark_dirty(g.household_id, parse_date(v.get("date") or date.today().isoformat()))
    audit("asset_created", "asset", a.id)
    SessionLocal.commit()
    return ok(_asset_out(a), 201)


def _create_initial_tx(a: Asset, acc: Account, ini: dict) -> None:
    d = parse_date(ini.get("date") or date.today().isoformat())
    qty = parse_dec(ini.get("quantity"), "quantity")
    price = parse_dec(ini.get("price"), "price")
    amount = parse_dec(ini.get("amount"), "amount")
    if amount is None and qty is not None and price is not None:
        amount = qty * price
    if amount is None:
        raise ApiError("Indica el importe o cantidad × precio de la operación inicial")
    kind = a.kind
    tx_type = ini.get("type") or ("loan_disbursement" if kind in ("mortgage", "loan") else
                                  "contribution" if kind == "pension" else
                                  "buy" if ini.get("from_cash") else "opening_balance")
    SessionLocal.add(Transaction(
        household_id=g.household_id, account_id=acc.id, asset_id=a.id, date=d, type=tx_type, quantity=qty,
        price=price, amount=amount, fee=parse_dec(ini.get("fee"), "fee") or ZERO,
        currency=(ini.get("currency") or a.currency).upper(), fx_rate=parse_dec(ini.get("fx_rate"), "fx_rate"),
        description=ini.get("description") or "Posición inicial",
        needs_review=bool(ini.get("needs_review", False))))
    mark_dirty(g.household_id, d)


@bp.get("/assets/<int:asset_id>")
def get_asset(asset_id: int):
    a = owned(Asset, asset_id)
    out = _asset_out(a)
    book = Book(SessionLocal, g.household_id)
    h = book.holdings()
    out["holding"] = next((r for r in h["assets"] if r["asset_id"] == a.id), None)
    txs = SessionLocal.execute(select(Transaction).where(Transaction.asset_id == a.id)
                               .order_by(Transaction.date.desc())).unique().scalars()
    out["transactions"] = [to_dict(t) for t in txs]
    out["valuations"] = [to_dict(v) for v in SessionLocal.execute(
        select(Valuation).where(Valuation.asset_id == a.id).order_by(Valuation.date.desc())).scalars()]
    if a.kind in ("mortgage", "loan"):
        sched = book.loan_schedule(a)
        if sched:
            from domain.loans import loan_summary
            out["schedule"] = sched
            out["loan_summary"] = loan_summary(sched, date.today())
    if a.kind == "bond" and (a.params or {}).get("maturity_date"):
        from domain.fixed_income import bond_coupon_schedule
        p = a.params
        qty = out["holding"]["quantity"] if out["holding"] else D(1)
        out["coupons"] = bond_coupon_schedule(D(p.get("face_value", 1000)) * D(qty or 1), p.get("coupon_rate", 0),
                                              int(p.get("frequency", 1)), date.fromisoformat(p["maturity_date"]),
                                              date.today(), date.fromisoformat(p["maturity_date"]))
    return ok(out)


@bp.put("/assets/<int:asset_id>")
def update_asset(asset_id: int):
    a = owned(Asset, asset_id)
    data = body()
    if "account_id" in data:
        a.account_id = owned(Account, data["account_id"]).id
    if "kind" in data:
        if data["kind"] not in ASSET_KINDS:
            return err("Tipo no válido")
        a.kind = data["kind"]
    _apply_asset_fields(a, data)
    mark_dirty(g.household_id, date(1970, 1, 1))
    SessionLocal.commit()
    return ok(_asset_out(a))


@bp.delete("/assets/<int:asset_id>")
def delete_asset(asset_id: int):
    a = owned(Asset, asset_id)
    SessionLocal.delete(a)
    mark_dirty(g.household_id, date(1970, 1, 1))
    audit("asset_deleted", "asset", asset_id)
    SessionLocal.commit()
    return ok({"deleted": asset_id})


# ── Valuations ───────────────────────────────────────────────────────────────

@bp.post("/assets/<int:asset_id>/valuations")
def add_valuation(asset_id: int):
    a = owned(Asset, asset_id)
    data = body()
    d = parse_date(data.get("date") or date.today().isoformat())
    unit = bool(data.get("is_unit_price", False))
    existing = SessionLocal.execute(select(Valuation).where(Valuation.asset_id == a.id, Valuation.date == d,
                                                            Valuation.is_unit_price == unit)).scalar()
    v = existing or Valuation(asset_id=a.id, date=d, is_unit_price=unit)
    v.value = parse_dec(data.get("value"), "value", True)
    v.source = data.get("source") or "manual"
    v.notes = data.get("notes")
    SessionLocal.add(v)
    mark_dirty(g.household_id, d)
    SessionLocal.commit()
    return ok(to_dict(v), 201)


@bp.delete("/valuations/<int:val_id>")
def delete_valuation(val_id: int):
    v = SessionLocal.get(Valuation, val_id)
    if not v:
        raise ApiError("No encontrado", 404)
    owned(Asset, v.asset_id)
    mark_dirty(g.household_id, v.date)
    SessionLocal.delete(v)
    SessionLocal.commit()
    return ok({"deleted": val_id})


# ── Transactions ─────────────────────────────────────────────────────────────

def _tx_from_payload(data: dict, tx: Transaction | None = None) -> Transaction:
    acc = owned(Account, data.get("account_id", tx.account_id if tx else None))
    t = data.get("type", tx.type if tx else None)
    if t not in TX_TYPES:
        raise ApiError(f"Tipo de movimiento no válido: {t}")
    asset = None
    asset_id = data.get("asset_id", tx.asset_id if tx else None)
    if asset_id:
        asset = owned(Asset, asset_id)
    needs_asset = t in ("buy", "sell", "dividend", "coupon", "split", "swap_out", "swap_in", "fund_transfer_out",
                        "fund_transfer_in", "maturity", "contribution", "benefit", "loan_disbursement",
                        "loan_payment", "write_off", "staking_reward", "airdrop", "rent")
    if needs_asset and asset is None:
        raise ApiError(f"El tipo '{t}' requiere un activo")
    tx = tx or Transaction(household_id=g.household_id)
    tx.account_id, tx.type = acc.id, t
    tx.asset_id = asset.id if asset else None
    tx.date = parse_date(data.get("date", tx.date.isoformat() if tx.date else None))
    tx.quantity = parse_dec(data.get("quantity", tx.quantity), "quantity")
    tx.price = parse_dec(data.get("price", tx.price), "price", positive=True)
    amount = parse_dec(data.get("amount", tx.amount if tx.id else None), "amount")
    if amount is None and tx.quantity is not None and tx.price is not None:
        amount = abs(tx.quantity * tx.price)
    if amount is None and t not in ("split",):
        raise ApiError("Falta el importe")
    if amount is not None and amount < 0 and t != "balance_adjustment":
        raise ApiError("El importe debe ser positivo; el tipo de movimiento indica el signo")
    tx.amount = amount or ZERO
    for k in ("fee", "tax_withheld", "tax_withheld_foreign"):
        setattr(tx, k, parse_dec(data.get(k, getattr(tx, k)), k, positive=True) or ZERO)
    tx.currency = str(data.get("currency") or tx.currency or (asset.currency if asset and t in (
        "buy", "sell", "dividend") else acc.currency)).upper()[:3]
    tx.fx_rate = parse_dec(data.get("fx_rate", tx.fx_rate), "fx_rate", positive=True)
    for k in ("description", "counterparty", "notes", "link_id", "source_country", "external_id"):
        if k in data:
            setattr(tx, k, data[k] or None)
    if "category_id" in data:
        tx.category_id = int(data["category_id"]) if data["category_id"] else None
    if "needs_review" in data:
        tx.needs_review = bool(data["needs_review"])
    if t == "split" and (tx.quantity is None or tx.quantity <= 0):
        raise ApiError("Para un split indica en 'quantity' el ratio (p.ej. 2 para un 2×1)")
    return tx


def tx_out(t: Transaction) -> dict:
    d = to_dict(t)
    d["asset_name"] = t.asset.name if t.asset else None
    return d


@bp.get("/transactions")
def list_transactions():
    a = request.args
    q = select(Transaction).where(Transaction.household_id == g.household_id)
    if a.get("account_id"):
        q = q.where(Transaction.account_id.in_([int(x) for x in a["account_id"].split(",")]))
    if a.get("asset_id"):
        q = q.where(Transaction.asset_id == int(a["asset_id"]))
    if a.get("type"):
        q = q.where(Transaction.type.in_(a["type"].split(",")))
    if a.get("from"):
        q = q.where(Transaction.date >= parse_date(a["from"]))
    if a.get("to"):
        q = q.where(Transaction.date <= parse_date(a["to"]))
    if a.get("category_id"):
        q = q.where(Transaction.category_id == int(a["category_id"]))
    if a.get("uncategorized") == "1":
        q = q.where(Transaction.category_id.is_(None), Transaction.type.in_(("income", "expense")))
    if a.get("needs_review") == "1":
        q = q.where(Transaction.needs_review.is_(True))
    if a.get("q"):
        like = f"%{a['q']}%"
        q = q.where(or_(Transaction.description.ilike(like), Transaction.counterparty.ilike(like),
                        Transaction.notes.ilike(like)))
    total = SessionLocal.execute(select(func.count()).select_from(q.subquery())).scalar()
    limit = min(int(a.get("limit", 200)), 2000)
    offset = int(a.get("offset", 0))
    rows = SessionLocal.execute(q.order_by(Transaction.date.desc(), Transaction.id.desc()).limit(limit)
                                .offset(offset)).unique().scalars()
    return ok({"total": total, "items": [tx_out(t) for t in rows]})


@bp.post("/transactions")
def create_transaction():
    data = body()
    tx = _tx_from_payload(data)
    if tx.type in ("income", "expense") and not tx.category_id:
        from services.budget import auto_category
        tx.category_id = auto_category(g.household_id, tx.description, tx.counterparty)
    SessionLocal.add(tx)
    mark_dirty(g.household_id, tx.date)
    SessionLocal.commit()
    return ok(tx_out(tx), 201)


@bp.put("/transactions/<int:tx_id>")
def update_transaction(tx_id: int):
    tx = owned(Transaction, tx_id)
    old_date = tx.date
    _tx_from_payload(body(), tx)
    mark_dirty(g.household_id, min(old_date, tx.date))
    SessionLocal.commit()
    return ok(tx_out(tx))


@bp.delete("/transactions/<int:tx_id>")
def delete_transaction(tx_id: int):
    tx = owned(Transaction, tx_id)
    linked = []
    if tx.link_id and request.args.get("linked", "1") == "1":
        linked = SessionLocal.execute(select(Transaction).where(Transaction.household_id == g.household_id,
                                                                Transaction.link_id == tx.link_id,
                                                                Transaction.id != tx.id)).unique().scalars().all()
    mark_dirty(g.household_id, tx.date)
    for t in [tx, *linked]:
        SessionLocal.delete(t)
    SessionLocal.commit()
    return ok({"deleted": [tx_id, *[t.id for t in linked]]})


@bp.post("/transactions/bulk")
def bulk_update():
    data = body()
    ids = [int(i) for i in data.get("ids", [])]
    rows = SessionLocal.execute(select(Transaction).where(Transaction.household_id == g.household_id,
                                                          Transaction.id.in_(ids))).unique().scalars().all()
    action = data.get("action")
    for t in rows:
        if action == "categorize":
            t.category_id = int(data["category_id"]) if data.get("category_id") else None
        elif action == "reviewed":
            t.needs_review = False
        elif action == "delete":
            SessionLocal.delete(t)
    if rows:
        mark_dirty(g.household_id, min(t.date for t in rows))
    SessionLocal.commit()
    return ok({"updated": len(rows)})


def _link() -> str:
    return uuid.uuid4().hex[:16]


@bp.post("/transactions/transfer")
def create_transfer():
    """Traspaso interno de efectivo entre dos cuentas propias (no cambia el patrimonio)."""
    data = body()
    src, dst = owned(Account, data.get("from_account_id")), owned(Account, data.get("to_account_id"))
    if src.id == dst.id:
        return err("Las cuentas de origen y destino deben ser distintas")
    d = parse_date(data.get("date"))
    amount = parse_dec(data.get("amount"), "amount", True, True)
    amount_in = parse_dec(data.get("amount_in"), "amount_in", positive=True) or amount
    fee = parse_dec(data.get("fee"), "fee", positive=True) or ZERO
    link = _link()
    desc = data.get("description") or f"Traspaso {src.name} → {dst.name}"
    SessionLocal.add_all([
        Transaction(household_id=g.household_id, account_id=src.id, date=d, type="transfer_out", amount=amount,
                    fee=fee, currency=(data.get("currency") or src.currency).upper(), link_id=link, description=desc),
        Transaction(household_id=g.household_id, account_id=dst.id, date=d, type="transfer_in", amount=amount_in,
                    currency=(data.get("currency_in") or data.get("currency") or dst.currency).upper(),
                    link_id=link, description=desc)])
    mark_dirty(g.household_id, d)
    SessionLocal.commit()
    return ok({"link_id": link}, 201)


@bp.post("/transactions/swap")
def create_swap():
    """Permuta cripto ↔ cripto (tributa como transmisión al valor de mercado)."""
    data = body()
    a_out, a_in = owned(Asset, data.get("from_asset_id")), owned(Asset, data.get("to_asset_id"))
    d = parse_date(data.get("date"))
    value = parse_dec(data.get("value"), "value", True, True)
    ccy = (data.get("currency") or "EUR").upper()
    link = _link()
    SessionLocal.add_all([
        Transaction(household_id=g.household_id, account_id=a_out.account_id, asset_id=a_out.id, date=d,
                    type="swap_out", quantity=parse_dec(data.get("from_quantity"), "from_quantity", True, True),
                    amount=value, fee=parse_dec(data.get("fee"), "fee") or ZERO, currency=ccy, link_id=link,
                    description=f"Permuta {a_out.name} → {a_in.name}"),
        Transaction(household_id=g.household_id, account_id=a_in.account_id, asset_id=a_in.id, date=d,
                    type="swap_in", quantity=parse_dec(data.get("to_quantity"), "to_quantity", True, True),
                    amount=value, currency=ccy, link_id=link, description=f"Permuta {a_out.name} → {a_in.name}")])
    mark_dirty(g.household_id, d)
    SessionLocal.commit()
    return ok({"link_id": link}, 201)


@bp.post("/transactions/fund-transfer")
def create_fund_transfer():
    """Traspaso entre fondos de inversión (art. 94 LIRPF: conserva fecha y coste fiscal)."""
    data = body()
    a_out, a_in = owned(Asset, data.get("from_asset_id")), owned(Asset, data.get("to_asset_id"))
    d = parse_date(data.get("date"))
    value = parse_dec(data.get("value"), "value", True, True)
    link = _link()
    eligible = a_out.transfer_eligible and a_in.transfer_eligible
    SessionLocal.add_all([
        Transaction(household_id=g.household_id, account_id=a_out.account_id, asset_id=a_out.id, date=d,
                    type="fund_transfer_out", quantity=parse_dec(data.get("from_quantity"), "from_quantity"),
                    amount=value, currency=a_out.currency, link_id=link, description=f"Traspaso a {a_in.name}"),
        Transaction(household_id=g.household_id, account_id=a_in.account_id, asset_id=a_in.id,
                    date=parse_date(data.get("date_in") or data.get("date")), type="fund_transfer_in",
                    quantity=parse_dec(data.get("to_quantity"), "to_quantity", True, True), amount=value,
                    currency=a_in.currency, link_id=link, description=f"Traspaso desde {a_out.name}")])
    mark_dirty(g.household_id, d)
    SessionLocal.commit()
    return ok({"link_id": link, "tax_deferred": eligible,
               "warning": None if eligible else "Uno de los productos no es traspasable: tributará como venta."}, 201)


# ── Documents (acopio documental) ────────────────────────────────────────────

def _doc_dir() -> Path:
    p = Config.DATA_DIR / "documents" / str(g.household_id)
    p.mkdir(parents=True, exist_ok=True)
    return p


@bp.get("/documents")
def list_documents():
    q = select(Document).where(Document.household_id == g.household_id)
    a = request.args
    if a.get("tax_year"):
        q = q.where(Document.tax_year == int(a["tax_year"]))
    if a.get("category"):
        q = q.where(Document.category == a["category"])
    if a.get("account_id"):
        q = q.where(Document.account_id == int(a["account_id"]))
    if a.get("asset_id"):
        q = q.where(Document.asset_id == int(a["asset_id"]))
    rows = SessionLocal.execute(q.order_by(Document.uploaded_at.desc())).scalars()
    return ok([to_dict(d, exclude={"storage_path"}) for d in rows])


@bp.post("/documents")
def upload_document():
    f = request.files.get("file")
    if f is None or not f.filename:
        return err("Adjunta un archivo")
    raw = f.read()
    if len(raw) > Config.MAX_UPLOAD_MB * 1024 * 1024:
        return err(f"El archivo supera {Config.MAX_UPLOAD_MB} MB")
    form = request.form
    category = form.get("category") or "other"
    if category not in DOC_CATEGORIES:
        return err("Categoría no válida")
    sha = hashlib.sha256(raw).hexdigest()
    dup = SessionLocal.execute(select(Document).where(Document.household_id == g.household_id,
                                                      Document.sha256 == sha)).scalar()
    if dup:
        return err(f"Este archivo ya está guardado como «{dup.title}»", 409)
    name = f"{uuid.uuid4().hex}.bin"
    (_doc_dir() / name).write_bytes(encrypt_bytes(raw))
    account_id = int(form["account_id"]) if form.get("account_id") else None
    asset_id = int(form["asset_id"]) if form.get("asset_id") else None
    if account_id:
        owned(Account, account_id)
    if asset_id:
        owned(Asset, asset_id)
    user_id = int(form["user_id"]) if form.get("user_id") else g.user.id
    if user_id not in {u.id for u in g.user.household.users}:
        return err("Titular no válido")
    doc = Document(household_id=g.household_id, user_id=user_id,
                   tax_year=int(form["tax_year"]) if form.get("tax_year") else None, category=category,
                   title=(form.get("title") or f.filename)[:255], filename=Path(f.filename).name[:255],
                   mime=f.mimetype or mimetypes.guess_type(f.filename)[0], size=len(raw), sha256=sha,
                   storage_path=name, encrypted=True, account_id=account_id, asset_id=asset_id,
                   checklist_key=form.get("checklist_key") or None, notes=form.get("notes"))
    SessionLocal.add(doc)
    audit("document_uploaded", "document", None, {"title": doc.title})
    SessionLocal.commit()
    return ok(to_dict(doc, exclude={"storage_path"}), 201)


@bp.get("/documents/<int:doc_id>/download")
def download_document(doc_id: int):
    doc = owned(Document, doc_id)
    path = _doc_dir() / doc.storage_path
    if not path.exists():
        return err("Archivo no encontrado en el almacenamiento", 404)
    data = path.read_bytes()
    if doc.encrypted:
        data = decrypt_bytes(data)
    disp = "inline" if request.args.get("inline") == "1" else "attachment"
    safe = doc.filename.replace('"', "")
    return Response(data, mimetype=doc.mime or "application/octet-stream",
                    headers={"Content-Disposition": f'{disp}; filename="{safe}"',
                             "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@bp.put("/documents/<int:doc_id>")
def update_document(doc_id: int):
    doc = owned(Document, doc_id)
    data = body()
    for k in ("title", "notes", "checklist_key"):
        if k in data:
            setattr(doc, k, data[k])
    if "category" in data and data["category"] in DOC_CATEGORIES:
        doc.category = data["category"]
    if "tax_year" in data:
        doc.tax_year = int(data["tax_year"]) if data["tax_year"] else None
    SessionLocal.commit()
    return ok(to_dict(doc, exclude={"storage_path"}))


@bp.delete("/documents/<int:doc_id>")
def delete_document(doc_id: int):
    doc = owned(Document, doc_id)
    path = _doc_dir() / doc.storage_path
    if path.exists():
        path.unlink()
    SessionLocal.delete(doc)
    audit("document_deleted", "document", doc_id)
    SessionLocal.commit()
    return ok({"deleted": doc_id})


@bp.get("/meta/enums")
def enums():
    return ok({"account_types": ACCOUNT_TYPES, "asset_kinds": {k: {"asset_class": v[0], "valuation": v[1]}
                                                               for k, v in ASSET_KINDS.items()},
               "tx_types": TX_TYPES, "price_sources": PRICE_SOURCES, "document_categories": DOC_CATEGORIES})

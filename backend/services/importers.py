"""Importers (G1, G2, G6) with preview → apply → undo.

Parsers return ``ParsedRow`` objects. Nothing is written until ``apply`` runs; every created transaction
carries ``import_batch_id`` so a whole import can be undone. Duplicates are detected by ``external_id``
(provider id or a content hash).

Formats
-------
* norma43   — AEB Norma 43 bank statements (fixed-width; spec-based).
* generic   — any CSV/XLSX with a user-supplied column mapping (recommended fallback for every bank/broker).
* degiro / ibkr_flex / binance / revolut — BETA presets built from publicly documented layouts; NOT verified
  against real exports. Always review the preview.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from sqlalchemy import func, select

from db import SessionLocal
from domain.money import D, ZERO
from models import ASSET_KINDS, Account, Asset, ImportBatch, Transaction
from services.budget import auto_category
from services.snapshots import mark_dirty

log = logging.getLogger(__name__)


@dataclass
class ParsedRow:
    date: date
    type: str
    amount: Decimal
    currency: str = "EUR"
    quantity: Decimal | None = None
    price: Decimal | None = None
    fee: Decimal = ZERO
    tax_withheld: Decimal = ZERO
    tax_withheld_foreign: Decimal = ZERO
    fx_rate: Decimal | None = None
    description: str | None = None
    counterparty: str | None = None
    external_id: str | None = None
    asset: dict | None = None        # {symbol, isin, name, currency, kind}
    source_country: str | None = None
    balance_after: Decimal | None = None
    warnings: list[str] = field(default_factory=list)


class ImportFormatError(ValueError):
    pass


# ── helpers ──────────────────────────────────────────────────────────────────

def _num(s: Any) -> Decimal | None:
    if s is None:
        return None
    if isinstance(s, (int, float, Decimal)):
        return D(s)
    t = str(s).strip().replace("\u00a0", "").replace(" ", "").replace("€", "").replace("$", "")
    if t in ("", "-", "—"):
        return None
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    if "," in t and "." in t:
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")   # 1.234,56
        else:
            t = t.replace(",", "")                     # 1,234.56
    elif "," in t:
        t = t.replace(",", ".")
    try:
        v = Decimal(t)
    except InvalidOperation:
        return None
    return -v if neg else v


def _date(s: Any, fmt: str | None = None) -> date | None:
    if s is None or s == "":
        return None
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    t = str(s).strip()
    fmts = ([fmt] if fmt else []) + ["%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d.%m.%Y", "%Y%m%d",
                                     "%d/%m/%y", "%m/%d/%Y"]
    candidates = [t, t.split(" ")[0], t.split("T")[0], t[:10]]
    for f in fmts:
        for c in candidates:
            try:
                return datetime.strptime(c, f).date()
            except ValueError:
                continue
    # ISO with time / timezone
    try:
        return datetime.fromisoformat(t.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _hash(*parts: Any) -> str:
    return "h:" + hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:24]


def read_table(raw: bytes, filename: str) -> list[dict]:
    """CSV (auto delimiter/encoding) or XLSX → list of dict rows (header = first non-empty row)."""
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        ws = wb.active
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        rows = [r for r in rows if any(c not in (None, "") for c in r)]
        if not rows:
            return []
        header = [str(h).strip() if h is not None else f"col{i}" for i, h in enumerate(rows[0])]
        return [dict(zip(header, r)) for r in rows[1:]]
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
        delim = dialect.delimiter
    except csv.Error:
        delim = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    rows = [r for r in reader if any(c.strip() for c in r)]
    if not rows:
        return []
    header = []
    seen: dict[str, int] = {}
    for i, h in enumerate(rows[0]):
        h = h.strip() or f"col{i}"
        if h in seen:
            seen[h] += 1
            h = f"{h}_{seen[h]}"
        else:
            seen[h] = 0
        header.append(h)
    return [dict(zip(header, r)) for r in rows[1:]]


def _get(row: dict, *names: str) -> Any:
    low = {str(k).strip().lower(): v for k, v in row.items()}
    for n in names:
        if n.lower() in low and low[n.lower()] not in (None, ""):
            return low[n.lower()]
    return None


# ── Norma 43 ─────────────────────────────────────────────────────────────────

def parse_norma43(raw: bytes) -> list[ParsedRow]:
    text = raw.decode("latin-1")
    rows: list[ParsedRow] = []
    account = None
    currency = "EUR"
    current: ParsedRow | None = None
    iso = {"978": "EUR", "840": "USD", "826": "GBP", "756": "CHF"}
    for line in text.splitlines():
        if len(line) < 2:
            continue
        code = line[:2]
        if code == "11":
            account = f"{line[2:6]}-{line[6:10]}-{line[10:20]}"
            currency = iso.get(line[47:50], "EUR")
            try:
                start = datetime.strptime(line[20:26], "%y%m%d").date()
                initial = Decimal(int(line[33:47])) / 100 * (-1 if line[32:33] == "1" else 1)
            except ValueError:
                start, initial = None, ZERO
            if start and initial:
                # applied only when the account has no history yet (see apply())
                rows.append(ParsedRow(date=start - timedelta(days=1), type="opening_balance", amount=initial,
                                      currency=currency, description="Saldo inicial (Norma 43)",
                                      external_id=_hash("n43-open", account, line[20:47])))
        elif code == "22":
            op_date = datetime.strptime(line[10:16], "%y%m%d").date()
            sign = line[27:28]  # 1 = debe (cargo), 2 = haber (abono)
            amount = Decimal(int(line[28:42])) / 100
            concept_common = line[22:24]
            doc = line[42:52].strip()
            ref1, ref2 = line[52:64].strip(), line[64:80].strip()
            current = ParsedRow(date=op_date, type="income" if sign == "2" else "expense", amount=amount,
                                currency=currency, description=" ".join(x for x in (ref2, ref1) if x) or None,
                                external_id=_hash("n43", account, line[2:80]))
            current.counterparty = None
            current.warnings = [] if concept_common else ["Sin concepto común"]
            rows.append(current)
        elif code == "23" and current is not None:
            extra = " ".join(line[4 + i * 38: 4 + (i + 1) * 38].strip() for i in range(2)).strip()
            if extra:
                current.description = (f"{current.description} · {extra}" if current.description else extra)[:500]
        elif code == "33":
            current = None
    if not any(r.type != "opening_balance" for r in rows):
        raise ImportFormatError("No se encontraron movimientos Norma 43 (registros tipo 22)")
    return rows


# ── Generic mapper ───────────────────────────────────────────────────────────

def parse_generic(table: list[dict], mapping: dict) -> list[ParsedRow]:
    """mapping keys: date, amount | (debit, credit), description, counterparty, type, quantity, price, fee,
    currency, symbol, isin, name, external_id, date_format, sign ('signed'|'positive_is_expense'),
    default_type (income/expense for signed bank rows, or buy/sell/... for brokers), type_map {value: tx_type}."""
    out = []
    if not mapping.get("date"):
        raise ImportFormatError("El mapeo debe indicar al menos la columna de fecha")
    tmap = {str(k).lower(): v for k, v in (mapping.get("type_map") or {}).items()}
    for i, r in enumerate(table):
        d = _date(r.get(mapping["date"]), mapping.get("date_format"))
        if d is None:
            continue
        amount = _num(r.get(mapping["amount"])) if mapping.get("amount") else None
        if amount is None and (mapping.get("debit") or mapping.get("credit")):
            debit = _num(r.get(mapping.get("debit"))) or ZERO
            credit = _num(r.get(mapping.get("credit"))) or ZERO
            amount = credit - abs(debit)
        qty = _num(r.get(mapping["quantity"])) if mapping.get("quantity") else None
        price = _num(r.get(mapping["price"])) if mapping.get("price") else None
        if amount is None and qty is not None and price is not None:
            amount = qty * price
        if amount is None:
            continue
        raw_type = str(r.get(mapping["type"]) or "").strip() if mapping.get("type") else ""
        t = tmap.get(raw_type.lower()) if raw_type else None
        if t is None:
            base = mapping.get("default_type")
            if base in (None, "", "auto", "income", "expense"):
                positive_is_expense = mapping.get("sign") == "positive_is_expense"
                is_out = (amount > 0) if positive_is_expense else (amount < 0)
                t = "expense" if is_out else "income"
            else:
                t = base
                if t in ("buy", "sell") and qty is not None and qty < 0:
                    t = "sell"
        asset = None
        if any(mapping.get(k) for k in ("symbol", "isin", "name")) and t in (
                "buy", "sell", "dividend", "interest", "coupon", "staking_reward"):
            asset = {"symbol": (str(r.get(mapping.get("symbol")) or "").strip() or None) if mapping.get("symbol") else None,
                     "isin": (str(r.get(mapping.get("isin")) or "").strip().upper() or None) if mapping.get("isin") else None,
                     "name": (str(r.get(mapping.get("name")) or "").strip() or None) if mapping.get("name") else None,
                     "kind": mapping.get("asset_kind", "stock")}
        ccy = (str(r.get(mapping["currency"])).strip().upper()[:3] if mapping.get("currency") and r.get(mapping["currency"])
               else mapping.get("default_currency", "EUR"))
        desc = str(r.get(mapping["description"]) or "").strip() if mapping.get("description") else None
        ext = str(r.get(mapping["external_id"])).strip() if mapping.get("external_id") and r.get(mapping["external_id"]) else \
            _hash("gen", d, t, amount, desc, qty, i if mapping.get("hash_with_row") else "")
        out.append(ParsedRow(date=d, type=t, amount=abs(amount), currency=ccy,
                             quantity=abs(qty) if qty is not None else None, price=abs(price) if price else None,
                             fee=abs(_num(r.get(mapping["fee"])) or ZERO) if mapping.get("fee") else ZERO,
                             description=desc or None,
                             counterparty=(str(r.get(mapping["counterparty"]) or "").strip() or None) if mapping.get("counterparty") else None,
                             external_id=ext, asset=asset))
    return out


# ── BETA presets (unverified layouts) ────────────────────────────────────────

def parse_degiro(table: list[dict]) -> list[ParsedRow]:
    """DEGIRO 'Transacciones/Transactions' CSV (BETA). Columns (ES/EN): Fecha/Date, Producto/Product, ISIN,
    Número/Quantity, Precio/Price (+ currency column), Valor/Value (EUR), Tipo de cambio/Exchange rate,
    Costes de transacción/Transaction and/or third, ID Orden/Order ID."""
    out = []
    for r in table:
        d = _date(_get(r, "Fecha", "Date"), "%d-%m-%Y")
        qty = _num(_get(r, "Número", "Numero", "Quantity", "Aantal"))
        if d is None or qty is None:
            continue
        price = _num(_get(r, "Precio", "Price", "Koers"))
        keys = list(r.keys())
        price_ccy = None
        for k in keys:
            if str(k).lower() in ("precio", "price", "koers"):
                idx = keys.index(k)
                if idx + 1 < len(keys):
                    price_ccy = str(r[keys[idx + 1]] or "").strip().upper() or None
        value_eur = _num(_get(r, "Valor", "Value", "Waarde"))
        fx_rate = _num(_get(r, "Tipo de cambio", "Exchange rate", "Wisselkoers"))
        fee = _num(_get(r, "Costes de transacción", "Costes de transacción y/o externos de la operación",
                        "Transaction and/or third", "Transaction costs", "Transactiekosten")) or ZERO
        isin = (_get(r, "ISIN") or "").strip().upper() or None
        name = _get(r, "Producto", "Product")
        t = "buy" if qty > 0 else "sell"
        ccy = price_ccy or "EUR"
        amount = abs(qty) * (price or ZERO)
        row = ParsedRow(date=d, type=t, amount=amount, currency=ccy, quantity=abs(qty), price=price,
                        fee=abs(fee), fx_rate=(D(1) / fx_rate) if fx_rate and ccy != "EUR" and fx_rate > 0 else None,
                        description=f"DEGIRO {name}", asset={"isin": isin, "name": name, "kind": "stock",
                                                             "currency": ccy},
                        external_id=_get(r, "ID Orden", "Order ID", "Order Id") or _hash("degiro", d, isin, qty, price))
        if fee and fee < 0 and ccy != "EUR":
            row.warnings.append("Comisión en EUR sobre operación en divisa: revisa el tipo de cambio")
        if value_eur is None:
            row.warnings.append("Sin columna de valor en EUR")
        out.append(row)
    return out


def parse_ibkr_flex(table: list[dict]) -> list[ParsedRow]:
    """IBKR Flex Query 'Trades' CSV (BETA) with fields: TradeDate, Symbol, ISIN, Description, AssetClass,
    Buy/Sell, Quantity, TradePrice, CurrencyPrimary, IBCommission, FXRateToBase, TransactionID."""
    out = []
    for r in table:
        d = _date(_get(r, "TradeDate", "Date/Time", "DateTime"))
        qty = _num(_get(r, "Quantity"))
        if d is None or qty is None:
            continue
        price = _num(_get(r, "TradePrice", "T. Price"))
        side = (_get(r, "Buy/Sell") or ("BUY" if qty > 0 else "SELL")).upper()
        ccy = (_get(r, "CurrencyPrimary", "Currency") or "USD").upper()
        ac = (_get(r, "AssetClass") or "STK").upper()
        kind = {"STK": "stock", "ETF": "etf", "BOND": "bond", "FUND": "fund", "CRYPTO": "crypto"}.get(ac, "stock")
        fxr = _num(_get(r, "FXRateToBase"))
        out.append(ParsedRow(date=d, type="buy" if side.startswith("B") else "sell", amount=abs(qty) * (price or ZERO),
                             currency=ccy, quantity=abs(qty), price=price, fee=abs(_num(_get(r, "IBCommission")) or ZERO),
                             fx_rate=fxr if fxr and ccy != "EUR" else None,
                             description=f"IBKR {_get(r, 'Description') or _get(r, 'Symbol')}",
                             asset={"symbol": _get(r, "Symbol"), "isin": (_get(r, "ISIN") or None), "kind": kind,
                                    "name": _get(r, "Description") or _get(r, "Symbol"), "currency": ccy},
                             external_id=_get(r, "TransactionID", "TradeID") or _hash("ibkr", d, _get(r, "Symbol"), qty, price)))
    return out


def parse_binance(table: list[dict]) -> list[ParsedRow]:
    """Binance spot trade history CSV (BETA): Date(UTC), Pair, Side, Price, Executed, Amount, Fee.
    Crypto-to-crypto trades become swaps (taxable)."""
    out = []
    quotes = ("EUR", "USDT", "USDC", "BUSD", "FDUSD", "BTC", "ETH", "BNB", "USD")
    for r in table:
        d = _date(_get(r, "Date(UTC)", "Date", "Time"))
        pair = (_get(r, "Pair", "Market", "Symbol") or "").upper()
        if not d or not pair:
            continue
        quote = next((q for q in quotes if pair.endswith(q)), None)
        base = pair[: -len(quote)] if quote else pair
        executed = _num(str(_get(r, "Executed") or "").rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")) or _num(_get(r, "Quantity"))
        amount = _num(str(_get(r, "Amount", "Total") or "").rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ"))
        price = _num(_get(r, "Price"))
        side = (_get(r, "Side", "Type") or "").upper()
        if executed is None or amount is None:
            continue
        fiat = quote in ("EUR", "USD")
        ccy = quote if fiat else "EUR"
        row = ParsedRow(date=d, type="buy" if side == "BUY" else "sell", amount=abs(amount) if fiat else ZERO,
                        currency=ccy, quantity=abs(executed), price=price if fiat else None,
                        description=f"Binance {pair} {side}",
                        asset={"symbol": f"{base}-EUR", "name": base, "kind": "crypto", "currency": "EUR"},
                        external_id=_hash("binance", d, pair, side, executed, amount))
        if not fiat:
            row.warnings.append(f"Operación contra {quote}: es una permuta. Introduce el valor en EUR y registra la "
                                "contrapartida (swap) para el cálculo fiscal correcto.")
        out.append(row)
    return out


def parse_revolut(table: list[dict]) -> list[ParsedRow]:
    """Revolut stocks account statement CSV (BETA): Date, Ticker, Type, Quantity, Price per share,
    Total Amount, Currency, FX Rate."""
    out = []
    for r in table:
        d = _date(_get(r, "Date"))
        typ = (_get(r, "Type") or "").upper()
        if not d or not typ:
            continue
        ccy = (_get(r, "Currency") or "USD").upper()
        total = _num(_get(r, "Total Amount", "Total"))
        qty = _num(_get(r, "Quantity"))
        price = _num(_get(r, "Price per share", "Price"))
        ticker = _get(r, "Ticker")
        if "BUY" in typ:
            t = "buy"
        elif "SELL" in typ:
            t = "sell"
        elif "DIVIDEND" in typ:
            t = "dividend"
        elif "TOP-UP" in typ or "TOPUP" in typ:
            t = "deposit"
        elif "WITHDRAW" in typ:
            t = "withdrawal"
        elif "FEE" in typ:
            t = "fee"
        elif "SPLIT" in typ:
            t = "split"
        else:
            continue
        asset = {"symbol": ticker, "name": ticker, "kind": "stock", "currency": ccy} if ticker else None
        out.append(ParsedRow(date=d, type=t, amount=abs(total or ZERO), currency=ccy,
                             quantity=abs(qty) if qty is not None and t in ("buy", "sell") else None,
                             price=price, asset=asset if t not in ("deposit", "withdrawal") else None,
                             description=f"Revolut {typ} {ticker or ''}".strip(),
                             external_id=_hash("revolut", d, typ, ticker, qty, total)))
    return out


PRESETS: dict[str, Callable[[list[dict]], list[ParsedRow]]] = {
    "degiro": parse_degiro, "ibkr_flex": parse_ibkr_flex, "binance": parse_binance, "revolut": parse_revolut,
}
FORMATS = {
    "norma43": {"label": "Extracto bancario Norma 43 (AEB)", "verified": True},
    "generic": {"label": "CSV / Excel genérico (mapeo de columnas)", "verified": True},
    "degiro": {"label": "DEGIRO — Transacciones (beta)", "verified": False},
    "ibkr_flex": {"label": "Interactive Brokers — Flex Query Trades (beta)", "verified": False},
    "binance": {"label": "Binance — historial de operaciones spot (beta)", "verified": False},
    "revolut": {"label": "Revolut — extracto de acciones (beta)", "verified": False},
}


def parse(raw: bytes, filename: str, fmt: str, mapping: dict | None = None) -> tuple[list[ParsedRow], list[str]]:
    if fmt == "norma43":
        return parse_norma43(raw), []
    table = read_table(raw, filename)
    if not table:
        raise ImportFormatError("El archivo no contiene filas")
    if fmt == "generic":
        return parse_generic(table, mapping or {}), []
    if fmt in PRESETS:
        rows = PRESETS[fmt](table)
        warn = [] if rows else ["El preset no reconoció ninguna fila: usa el mapeo genérico."]
        return rows, warn
    raise ImportFormatError(f"Formato desconocido: {fmt}")


def columns(raw: bytes, filename: str) -> dict:
    table = read_table(raw, filename)
    return {"columns": list(table[0].keys()) if table else [], "sample": table[:5], "rows": len(table)}


# ── preview / apply / undo ───────────────────────────────────────────────────

def _existing_ids(household_id: int, account_id: int) -> set[str]:
    return {e for (e,) in SessionLocal.execute(select(Transaction.external_id).where(
        Transaction.household_id == household_id, Transaction.account_id == account_id,
        Transaction.external_id.is_not(None)))}


def preview(household_id: int, account_id: int, rows: list[ParsedRow]) -> dict:
    existing = _existing_ids(household_id, account_id)
    out, dup = [], 0
    for r in rows:
        is_dup = bool(r.external_id and r.external_id in existing)
        dup += is_dup
        d = asdict(r)
        d["duplicate"] = is_dup
        out.append(d)
    return {"rows": out, "count": len(rows), "duplicates": dup, "new": len(rows) - dup}


def _find_or_create_asset(household_id: int, acc: Account, spec: dict, created: list[int]) -> Asset:
    q = select(Asset).where(Asset.household_id == household_id, Asset.account_id == acc.id)
    if spec.get("isin"):
        a = SessionLocal.execute(q.where(Asset.isin == spec["isin"])).scalars().first()
        if a:
            return a
    if spec.get("symbol"):
        a = SessionLocal.execute(q.where(Asset.symbol == spec["symbol"])).scalars().first()
        if a:
            return a
    if spec.get("name"):
        a = SessionLocal.execute(q.where(Asset.name == spec["name"])).scalars().first()
        if a:
            return a
    kind = spec.get("kind") if spec.get("kind") in ASSET_KINDS else "stock"
    a = Asset(household_id=household_id, account_id=acc.id, kind=kind, asset_class=ASSET_KINDS[kind][0],
              name=(spec.get("name") or spec.get("symbol") or spec.get("isin") or "Activo importado")[:200],
              symbol=spec.get("symbol"), isin=spec.get("isin"), currency=(spec.get("currency") or acc.currency),
              price_source="yfinance" if spec.get("symbol") else "manual", params={},
              needs_review=not spec.get("symbol"), listed=kind != "fund", transfer_eligible=kind == "fund")
    SessionLocal.add(a)
    SessionLocal.flush()
    created.append(a.id)
    return a


def apply(household_id: int, account_id: int, rows: list[ParsedRow], source: str, filename: str | None,
          skip_duplicates: bool = True, selected: set[int] | None = None) -> ImportBatch:
    acc = SessionLocal.get(Account, account_id)
    existing = _existing_ids(household_id, account_id)
    batch = ImportBatch(household_id=household_id, source=source, filename=filename, account_id=account_id,
                        row_count=len(rows))
    SessionLocal.add(batch)
    SessionLocal.flush()
    created_assets: list[int] = []
    created = skipped = 0
    min_date = None
    has_history = bool(SessionLocal.execute(select(func.count(Transaction.id)).where(
        Transaction.account_id == account_id)).scalar())
    for i, r in enumerate(rows):
        if selected is not None and i not in selected:
            skipped += 1
            continue
        if r.type == "opening_balance" and has_history and not r.asset:
            skipped += 1  # the account already has movements: an extra opening balance would double count
            continue
        if skip_duplicates and r.external_id and r.external_id in existing:
            skipped += 1
            continue
        asset = _find_or_create_asset(household_id, acc, r.asset, created_assets) if r.asset else None
        tx = Transaction(household_id=household_id, account_id=acc.id, asset_id=asset.id if asset else None,
                         date=r.date, type=r.type, quantity=r.quantity, price=r.price, amount=r.amount, fee=r.fee,
                         tax_withheld=r.tax_withheld, tax_withheld_foreign=r.tax_withheld_foreign,
                         currency=r.currency, fx_rate=r.fx_rate, description=(r.description or "")[:500] or None,
                         counterparty=r.counterparty, external_id=r.external_id, import_batch_id=batch.id,
                         source_country=r.source_country, needs_review=bool(r.warnings))
        if r.type in ("income", "expense", "deposit", "withdrawal"):
            tx.category_id = auto_category(household_id, r.description, r.counterparty)
        SessionLocal.add(tx)
        if r.external_id:
            existing.add(r.external_id)
        created += 1
        min_date = r.date if min_date is None or r.date < min_date else min_date
    batch.created_count, batch.skipped_count = created, skipped
    batch.summary = {"created_assets": created_assets}
    if min_date:
        mark_dirty(household_id, min_date)
    SessionLocal.commit()
    return batch


def undo(batch: ImportBatch) -> int:
    txs = SessionLocal.execute(select(Transaction).where(Transaction.import_batch_id == batch.id)).unique().scalars().all()
    min_date = min((t.date for t in txs), default=None)
    for t in txs:
        SessionLocal.delete(t)
    SessionLocal.flush()
    for aid in (batch.summary or {}).get("created_assets", []):
        a = SessionLocal.get(Asset, aid)
        if a is not None:
            left = SessionLocal.execute(select(Transaction.id).where(Transaction.asset_id == aid).limit(1)).first()
            if not left:
                SessionLocal.delete(a)
    batch.status, batch.undone_at = "undone", datetime.utcnow()
    if min_date:
        mark_dirty(batch.household_id, min_date)
    SessionLocal.commit()
    return len(txs)


# ── v1 → v2 migration ────────────────────────────────────────────────────────

def migrate_v1(household_id: int, owner_id: int, legacy_path: str, source_name: str | None = None) -> dict:
    """Import the legacy single-table portfolio (assets) as an untracked-cash broker account.
    Rows without purchase_date get the creation date and are flagged needs_review (no invented tax date)."""
    con = sqlite3.connect(legacy_path)
    con.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in con.execute("SELECT * FROM assets")]
    except sqlite3.Error as exc:
        raise ImportFormatError(f"No es una base de datos v1 válida: {exc}") from exc
    finally:
        con.close()
    from models import AccountOwner
    acc = Account(household_id=household_id, name="Cartera v1 (migrada)", type="broker", currency="USD",
                  country="ES", track_cash=False, params={}, notes="Importada desde InvestDashboard v1. "
                  "Revisa la entidad, país (Modelo 720) y divisa de cada activo.")
    SessionLocal.add(acc)
    SessionLocal.flush()
    acc.owners.append(AccountOwner(user_id=owner_id, share=D(1)))
    batch = ImportBatch(household_id=household_id, source="v1", filename=(source_name or legacy_path)[:255],
                        account_id=acc.id,
                        row_count=len(rows))
    SessionLocal.add(batch)
    SessionLocal.flush()
    flagged = 0
    created_assets = []
    for r in rows:
        kind = {"stock": "stock", "etf": "etf", "crypto": "crypto"}.get(r.get("asset_type"), "stock")
        a = Asset(household_id=household_id, account_id=acc.id, kind=kind, asset_class=ASSET_KINDS[kind][0],
                  name=r["name"], symbol=r["ticker"], currency=(r.get("currency") or "USD").upper(),
                  price_source="yfinance", params={}, notes=r.get("notes"), listed=True)
        SessionLocal.add(a)
        SessionLocal.flush()
        created_assets.append(a.id)
        pd = r.get("purchase_date")
        review = not pd
        d = date.fromisoformat(pd[:10]) if pd else date.fromisoformat(str(r.get("created_at") or date.today())[:10])
        flagged += review
        if review:
            a.needs_review = True
        qty, cost = D(r["quantity"]), D(r["avg_cost"])
        invested = D(r.get("amount_invested") or 0)
        total = invested if r.get("input_mode") == "amount" and invested > 0 else qty * cost
        SessionLocal.add(Transaction(household_id=household_id, account_id=acc.id, asset_id=a.id, date=d,
                                     type="opening_balance", quantity=qty, price=cost, amount=total,
                                     currency=a.currency, import_batch_id=batch.id, needs_review=review,
                                     description="Posición migrada de v1",
                                     notes=None if pd else "Fecha de compra desconocida en v1: revisa la fecha y el coste fiscal."))
    batch.created_count = len(rows)
    batch.summary = {"created_assets": created_assets, "needs_review": flagged}
    mark_dirty(household_id, date(1970, 1, 1))
    SessionLocal.commit()
    return {"account_id": acc.id, "assets": len(rows), "needs_review": flagged, "batch_id": batch.id}


# ── Backup / restore (G6) ────────────────────────────────────────────────────

BACKUP_TABLES = ("accounts", "account_owners", "assets_v2", "categories", "category_rules", "budgets",
                 "import_batches", "documents", "transactions", "valuations", "goals", "target_allocations",
                 "recurring_contributions", "alerts", "market_offers", "tax_carryforwards", "tax_year_profiles",
                 "filings_720")


def export_backup(household_id: int) -> dict:
    """Full logical backup of a household (secrets such as IBAN/API keys are exported decrypted only if
    include_secrets; documents' binary content is not included — copy DATA_DIR/documents separately)."""
    from db import Base
    import models  # noqa: F401
    meta = Base.metadata
    from models import Household, User
    hh = SessionLocal.get(Household, household_id)
    users = SessionLocal.execute(select(User).where(User.household_id == household_id)).scalars().all()
    user_ids = [u.id for u in users]
    data: dict[str, Any] = {"format": "investdashboard-backup", "version": 2, "exported_at": datetime.utcnow().isoformat(),
                            "household": {"name": hh.name, "base_currency": hh.base_currency, "settings": hh.settings},
                            "users": [{"id": u.id, "email": u.email, "display_name": u.display_name, "role": u.role,
                                       "tax_residence": u.tax_residence} for u in users], "tables": {}}
    conn = SessionLocal.connection()
    for name in BACKUP_TABLES:
        t = meta.tables[name]
        if "household_id" in t.c:
            q = t.select().where(t.c.household_id == household_id)
        elif name == "account_owners":
            acc = meta.tables["accounts"]
            q = t.select().where(t.c.account_id.in_(select(acc.c.id).where(acc.c.household_id == household_id)))
        elif name == "valuations":
            ast = meta.tables["assets_v2"]
            q = t.select().where(t.c.asset_id.in_(select(ast.c.id).where(ast.c.household_id == household_id)))
        elif "user_id" in t.c:
            q = t.select().where(t.c.user_id.in_(user_ids))
        else:
            continue
        rows = []
        for row in conn.execute(q).mappings():
            rec = {}
            for k, v in row.items():
                if k == "iban":
                    v = None   # encrypted at rest; not exported
                if isinstance(v, Decimal):
                    v = str(v)  # keep exact precision
                rec[k] = v.isoformat() if hasattr(v, "isoformat") else v
            rows.append(rec)
        data["tables"][name] = rows
    return data


def restore_backup(household_id: int, data: dict, user_map: dict[int, int]) -> dict:
    """Restore into an EMPTY household. IDs are remapped; users are mapped through `user_map` (old→new)."""
    from db import Base
    import models  # noqa: F401
    if data.get("format") != "investdashboard-backup":
        raise ImportFormatError("No es una copia de seguridad de InvestDashboard")
    if SessionLocal.execute(select(Account.id).where(Account.household_id == household_id).limit(1)).first():
        raise ImportFormatError("El hogar de destino ya tiene datos: restaura en un hogar vacío")
    meta = Base.metadata
    conn = SessionLocal.connection()
    idmap: dict[str, dict[int, int]] = {}
    fk_targets = {"account_id": "accounts", "asset_id": "assets_v2", "category_id": "categories",
                  "import_batch_id": "import_batches", "document_id": "documents", "parent_id": "categories",
                  "alert_id": "alerts"}
    counts = {}
    # existing default categories from seed would collide by name — remove them first
    from models import Category, CategoryRule
    SessionLocal.query(CategoryRule).filter_by(household_id=household_id).delete()
    SessionLocal.query(Category).filter_by(household_id=household_id).delete()
    SessionLocal.flush()
    for name in BACKUP_TABLES:
        t = meta.tables[name]
        idmap[name] = {}
        n = 0
        for rec in data["tables"].get(name, []):
            rec = dict(rec)
            old_id = rec.pop("id", None)
            if "household_id" in t.c:
                rec["household_id"] = household_id
            if "user_id" in rec and rec["user_id"] is not None:
                rec["user_id"] = user_map.get(int(rec["user_id"]))
                if rec["user_id"] is None:
                    continue
            for col, target in fk_targets.items():
                if col in rec and rec[col] is not None and target in idmap:
                    rec[col] = idmap[target].get(int(rec[col]))
            for col in t.c:
                v = rec.get(col.name)
                if v is not None and col.type.__class__.__name__ in ("Date",) and isinstance(v, str):
                    rec[col.name] = date.fromisoformat(v[:10])
                elif v is not None and col.type.__class__.__name__ in ("DateTime",) and isinstance(v, str):
                    rec[col.name] = datetime.fromisoformat(v)
                elif v is not None and col.type.__class__.__name__ == "JSONText" and isinstance(v, str):
                    try:
                        rec[col.name] = json.loads(v)
                    except ValueError:
                        pass
            if name == "goals":
                for col, target in (("account_ids", "accounts"), ("asset_ids", "assets_v2")):
                    if rec.get(col):
                        ids = json.loads(rec[col]) if isinstance(rec[col], str) else rec[col]
                        rec[col] = [idmap[target][int(x)] for x in ids if int(x) in idmap[target]]
            if name == "target_allocations" and rec.get("dimension") == "asset" and rec.get("key", "").isdigit():
                rec["key"] = str(idmap["assets_v2"].get(int(rec["key"]), rec["key"]))
            rec = {k: v for k, v in rec.items() if k in t.c}
            res = conn.execute(t.insert().values(**rec))
            if old_id is not None and res.inserted_primary_key:
                idmap[name][int(old_id)] = res.inserted_primary_key[0]
            n += 1
        counts[name] = n
    mark_dirty(household_id, date(1970, 1, 1))
    SessionLocal.commit()
    return counts

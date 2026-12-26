"""External account aggregation adapters (G3, G4). NOT TESTED WITH REAL ACCOUNTS — they require the user's
own credentials. All calls are read-only.

* Enable Banking (PSD2 AIS) — JWT RS256 signed with the application's private key.
  Docs: https://enablebanking.com/docs/api/reference/
* GoCardless Bank Account Data (ex-Nordigen) — new sign-ups reportedly closed; kept for existing credentials.
  Docs: https://developer.gocardless.com/bank-account-data/overview
* Crypto exchanges via ccxt (read-only API keys): balances + recent trades.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import requests
from sqlalchemy import select

from config import Config
from db import SessionLocal
from domain.money import D, ZERO
from models import ASSET_KINDS, Account, Asset, BankConnection, ExchangeConnection, Transaction
from services import importers as imp
from services import prices

log = logging.getLogger(__name__)


class IntegrationError(RuntimeError):
    pass


# ── Enable Banking ───────────────────────────────────────────────────────────

class EnableBanking:
    BASE = "https://api.enablebanking.com"

    def __init__(self) -> None:
        if not (Config.ENABLE_BANKING_APP_ID and Config.ENABLE_BANKING_KEY_PATH):
            raise IntegrationError("Enable Banking no configurado (ENABLE_BANKING_APP_ID / ENABLE_BANKING_KEY_PATH)")
        self.app_id = Config.ENABLE_BANKING_APP_ID
        self.key = Path(Config.ENABLE_BANKING_KEY_PATH).read_text()

    def _headers(self) -> dict:
        import jwt
        now = int(time.time())
        token = jwt.encode({"iss": "enablebanking.com", "aud": "api.enablebanking.com", "iat": now, "exp": now + 3600},
                           self.key, algorithm="RS256", headers={"kid": self.app_id})
        return {"Authorization": f"Bearer {token}"}

    def _req(self, method: str, path: str, **kw) -> dict:
        r = requests.request(method, self.BASE + path, headers=self._headers(), timeout=30, **kw)
        if r.status_code >= 400:
            raise IntegrationError(f"Enable Banking {r.status_code}: {r.text[:300]}")
        return r.json()

    def institutions(self, country: str = "ES") -> list[dict]:
        data = self._req("GET", "/aspsps", params={"country": country})
        return [{"id": a["name"], "name": a["name"], "country": a.get("country", country), "logo": a.get("logo")}
                for a in data.get("aspsps", [])]

    def start(self, institution: str, country: str, state: str) -> str:
        valid = (datetime.utcnow() + timedelta(days=89)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        data = self._req("POST", "/auth", json={"access": {"valid_until": valid},
                                                 "aspsp": {"name": institution, "country": country}, "state": state,
                                                 "redirect_url": Config.ENABLE_BANKING_REDIRECT_URL,
                                                 "psu_type": "personal"})
        return data["url"]

    def complete(self, code: str) -> dict:
        return self._req("POST", "/sessions", json={"code": code})

    def transactions(self, account_uid: str, date_from: date) -> list[dict]:
        out, cont = [], None
        while True:
            params = {"date_from": date_from.isoformat()}
            if cont:
                params["continuation_key"] = cont
            data = self._req("GET", f"/accounts/{account_uid}/transactions", params=params)
            out += data.get("transactions", [])
            cont = data.get("continuation_key")
            if not cont:
                return out

    def balance(self, account_uid: str) -> Decimal | None:
        data = self._req("GET", f"/accounts/{account_uid}/balances")
        for b in data.get("balances", []):
            amt = (b.get("balance_amount") or {}).get("amount")
            if amt is not None:
                return D(amt)
        return None

    @staticmethod
    def to_rows(txs: list[dict]) -> list[imp.ParsedRow]:
        rows = []
        for t in txs:
            amt = D((t.get("transaction_amount") or {}).get("amount") or 0)
            ccy = (t.get("transaction_amount") or {}).get("currency") or "EUR"
            credit = t.get("credit_debit_indicator") == "CRDT"
            d = imp._date(t.get("booking_date") or t.get("value_date"))
            if d is None:
                continue
            info = " ".join(t.get("remittance_information") or [])
            party = ((t.get("creditor") or {}).get("name") if not credit else (t.get("debtor") or {}).get("name"))
            rows.append(imp.ParsedRow(date=d, type="income" if credit else "expense", amount=abs(amt), currency=ccy,
                                      description=info[:500] or None, counterparty=party,
                                      external_id=t.get("entry_reference") or t.get("transaction_id") or
                                      imp._hash("eb", d, amt, info)))
        return rows


# ── GoCardless Bank Account Data ─────────────────────────────────────────────

class GoCardless:
    BASE = "https://bankaccountdata.gocardless.com/api/v2"

    def __init__(self) -> None:
        if not (Config.GOCARDLESS_SECRET_ID and Config.GOCARDLESS_SECRET_KEY):
            raise IntegrationError("GoCardless no configurado (GOCARDLESS_SECRET_ID / GOCARDLESS_SECRET_KEY)")
        r = requests.post(f"{self.BASE}/token/new/", json={"secret_id": Config.GOCARDLESS_SECRET_ID,
                                                           "secret_key": Config.GOCARDLESS_SECRET_KEY}, timeout=30)
        if r.status_code >= 400:
            raise IntegrationError(f"GoCardless token {r.status_code}: {r.text[:200]}")
        self.token = r.json()["access"]

    def _req(self, method: str, path: str, **kw) -> dict:
        r = requests.request(method, self.BASE + path, headers={"Authorization": f"Bearer {self.token}"},
                             timeout=30, **kw)
        if r.status_code >= 400:
            raise IntegrationError(f"GoCardless {r.status_code}: {r.text[:300]}")
        return r.json()

    def institutions(self, country: str = "ES") -> list[dict]:
        return [{"id": i["id"], "name": i["name"], "country": country, "logo": i.get("logo")}
                for i in self._req("GET", "/institutions/", params={"country": country.lower()})]

    def start(self, institution: str, redirect: str, reference: str) -> tuple[str, str]:
        req = self._req("POST", "/requisitions/", json={"redirect": redirect, "institution_id": institution,
                                                         "reference": reference, "user_language": "ES"})
        return req["id"], req["link"]

    def accounts(self, requisition_id: str) -> list[str]:
        return self._req("GET", f"/requisitions/{requisition_id}/").get("accounts", [])

    def transactions(self, account_id: str, date_from: date) -> list[dict]:
        data = self._req("GET", f"/accounts/{account_id}/transactions/", params={"date_from": date_from.isoformat()})
        return (data.get("transactions") or {}).get("booked", [])

    def balance(self, account_id: str) -> Decimal | None:
        data = self._req("GET", f"/accounts/{account_id}/balances/")
        for b in data.get("balances", []):
            amt = (b.get("balanceAmount") or {}).get("amount")
            if amt is not None:
                return D(amt)
        return None

    @staticmethod
    def to_rows(txs: list[dict]) -> list[imp.ParsedRow]:
        rows = []
        for t in txs:
            amt = D((t.get("transactionAmount") or {}).get("amount") or 0)
            d = imp._date(t.get("bookingDate") or t.get("valueDate"))
            if d is None:
                continue
            info = t.get("remittanceInformationUnstructured") or " ".join(t.get("remittanceInformationUnstructuredArray") or [])
            rows.append(imp.ParsedRow(date=d, type="income" if amt > 0 else "expense", amount=abs(amt),
                                      currency=(t.get("transactionAmount") or {}).get("currency") or "EUR",
                                      description=(info or "")[:500] or None,
                                      counterparty=t.get("creditorName") if amt < 0 else t.get("debtorName"),
                                      external_id=t.get("transactionId") or t.get("internalTransactionId") or
                                      imp._hash("gc", d, amt, info)))
        return rows


def provider(name: str):
    if name == "enable_banking":
        return EnableBanking()
    if name == "gocardless":
        return GoCardless()
    raise IntegrationError(f"Proveedor desconocido: {name}")


def providers_status() -> list[dict]:
    return [
        {"id": "enable_banking", "name": "Enable Banking (PSD2)",
         "configured": bool(Config.ENABLE_BANKING_APP_ID and Config.ENABLE_BANKING_KEY_PATH),
         "note": "Requiere registrar una aplicación en Enable Banking y su clave privada."},
        {"id": "gocardless", "name": "GoCardless Bank Account Data",
         "configured": bool(Config.GOCARDLESS_SECRET_ID and Config.GOCARDLESS_SECRET_KEY),
         "note": "Según fuentes públicas ya no admite registros nuevos; solo para credenciales existentes."},
    ]


def opening_from_balance(household_id: int, acc: Account, rows: list[imp.ParsedRow], balance: Decimal,
                         source: str) -> Transaction | None:
    """For an account with no history: opening balance = real balance − net of the movements being imported,
    dated the day before the first movement, so the ledger ends at the bank's balance."""
    from sqlalchemy import func
    existing = SessionLocal.execute(select(func.count(Transaction.id)).where(
        Transaction.account_id == acc.id)).scalar() or 0
    if existing or not rows:
        return None
    net = sum(((r.amount if r.type in ("income", "deposit", "transfer_in") else -r.amount) - r.fee
               for r in rows), ZERO)
    first = min(r.date for r in rows)
    tx = Transaction(household_id=household_id, account_id=acc.id, date=first - timedelta(days=1),
                     type="opening_balance", amount=balance - net, currency=acc.currency,
                     description=f"Saldo inicial calculado ({source})", external_id=f"{source}:opening")
    SessionLocal.add(tx)
    return tx


def sync_bank(conn: BankConnection, days: int = 90) -> dict:
    p = provider(conn.provider)
    since = (conn.last_sync_at.date() - timedelta(days=5)) if conn.last_sync_at else date.today() - timedelta(days=days)
    results = {}
    for ext_id, local_id in (conn.account_map or {}).items():
        if not local_id:
            continue
        acc = SessionLocal.get(Account, int(local_id))
        if acc is None or acc.household_id != conn.household_id:
            continue
        rows = p.to_rows(p.transactions(ext_id, since))
        bal = None
        if hasattr(p, "balance"):
            try:
                bal = p.balance(ext_id)
            except IntegrationError as exc:
                log.warning("balance %s: %s", ext_id, exc)
        opening = opening_from_balance(conn.household_id, acc, rows, bal, f"bank:{conn.provider}") \
            if bal is not None else None
        batch = imp.apply(conn.household_id, acc.id, rows, f"bank:{conn.provider}", None)
        results[ext_id] = {"created": batch.created_count, "skipped": batch.skipped_count,
                           "opening_balance": str(opening.amount) if opening is not None else None}
        if bal is not None:
            acc.params = {**(acc.params or {}), "bank_balance": str(bal),
                          "bank_balance_at": datetime.utcnow().isoformat()}
    conn.last_sync_at = datetime.utcnow()
    conn.last_error = None
    SessionLocal.commit()
    return results


# ── Crypto exchanges (ccxt) ──────────────────────────────────────────────────

SUPPORTED_EXCHANGES = ("binance", "kraken", "coinbase", "bitvavo", "bitstamp", "bitpanda", "kucoin", "okx", "bybit")


def _client(conn: ExchangeConnection):
    import ccxt
    if conn.exchange not in SUPPORTED_EXCHANGES or not hasattr(ccxt, conn.exchange):
        raise IntegrationError(f"Exchange no soportado: {conn.exchange}")
    cfg = {"apiKey": conn.api_key, "secret": conn.api_secret, "enableRateLimit": True, "timeout": 30000}
    if conn.passphrase:
        cfg["password"] = conn.passphrase
    return getattr(ccxt, conn.exchange)(cfg)


def test_exchange(conn: ExchangeConnection) -> dict:
    ex = _client(conn)
    bal = ex.fetch_balance()
    return {"currencies": sorted(k for k, v in (bal.get("total") or {}).items() if v)}


FIAT = {"EUR", "USD", "GBP", "CHF"}
TOLERANCE = D("0.00000001")


def _trade_row(conn: ExchangeConnection, base: str, quote: str, t: dict) -> imp.ParsedRow:
    qty = D(str(t["amount"]))
    fee = t.get("fee") or {}
    fee_cost, fee_ccy = D(str(fee.get("cost") or 0)), (fee.get("currency") or quote).upper()
    warnings: list[str] = []
    fee_quote = ZERO
    if fee_cost:
        if fee_ccy == quote:
            fee_quote = fee_cost
        elif fee_ccy == base:
            # fee paid in the coin itself: fewer units received (buy) or more units leave (sell)
            qty = qty - fee_cost if t["side"] == "buy" else qty + fee_cost
        else:
            warnings.append(f"Comisión pagada en {fee_ccy} ({fee_cost}); regístrala aparte si quieres deducirla")
    return imp.ParsedRow(
        date=datetime.utcfromtimestamp(t["timestamp"] / 1000).date(),
        type="buy" if t["side"] == "buy" else "sell", amount=D(str(t["cost"])), currency=quote,
        quantity=qty, price=D(str(t["price"])), fee=fee_quote, description=f"{conn.exchange} {base}/{quote}",
        external_id=f"{conn.exchange}:{t['id']}", warnings=warnings,
        asset={"symbol": f"{base}-EUR", "name": base, "kind": "crypto", "currency": "EUR"})


def _fiat_rows(conn: ExchangeConnection, ex, since_ms: int) -> list[imp.ParsedRow]:
    rows = []
    for fetch, cap, typ in (("fetch_deposits", "fetchDeposits", "deposit"),
                            ("fetch_withdrawals", "fetchWithdrawals", "withdrawal")):
        if not (getattr(ex, "has", {}) or {}).get(cap):
            continue
        try:
            items = getattr(ex, fetch)(since=since_ms)
        except Exception as exc:  # noqa: BLE001 — exchange-specific failures
            log.info("%s %s: %s", conn.exchange, fetch, exc)
            continue
        for x in items:
            ccy = (x.get("currency") or "").upper()
            if ccy not in FIAT or (x.get("status") not in (None, "ok")):
                continue
            rows.append(imp.ParsedRow(
                date=datetime.utcfromtimestamp(x["timestamp"] / 1000).date(), type=typ,
                amount=D(str(x["amount"])), currency=ccy, fee=D(str((x.get("fee") or {}).get("cost") or 0)),
                description=f"{conn.exchange} {'ingreso' if typ == 'deposit' else 'retirada'} {ccy}",
                external_id=f"{conn.exchange}:{typ}:{x.get('id') or x.get('txid')}",
                warnings=["Si viene de/va a otra cuenta tuya, vincúlalo como traspaso interno"]))
    return rows


def sync_exchange(conn: ExchangeConnection, client=None) -> dict:
    """Read-only sync. Imports trades quoted in fiat and fiat deposits/withdrawals since the last sync.

    It NEVER invents sales: a coin balance lower than the ledger (withdrawal to an own wallet, a sale in a
    non-fiat pair, fees…) is reported as a discrepancy for the user to classify, because writing a 'sell'
    would create a taxable disposal. A higher balance without history is recorded as an 'opening_balance'
    flagged for review (unknown acquisition cost)."""
    from services.snapshots import mark_dirty
    from services.valuation import Book
    ex = client or _client(conn)
    acc = SessionLocal.get(Account, conn.account_id)
    totals = {k.upper(): D(str(v)) for k, v in ((ex.fetch_balance() or {}).get("total") or {}).items() if v}
    since_ms = int((conn.last_sync_at or (datetime.utcnow() - timedelta(days=365))).timestamp() * 1000)
    held_assets = {a.symbol[:-4].upper(): a for a in SessionLocal.execute(
        select(Asset).where(Asset.account_id == acc.id, Asset.kind == "crypto")).scalars()
        if a.symbol and a.symbol.upper().endswith("-EUR")}
    coins = (set(totals) - FIAT) | set(held_assets)
    try:
        markets = ex.load_markets()
    except Exception as exc:  # noqa: BLE001
        raise IntegrationError(f"No se pudieron cargar los mercados: {exc}") from exc
    rows: list[imp.ParsedRow] = []
    non_fiat_pairs = []
    for base in sorted(coins):
        for quote in ("EUR", "USD"):
            sym = f"{base}/{quote}"
            if sym not in markets:
                continue
            try:
                trades = ex.fetch_my_trades(sym, since=since_ms)
            except Exception as exc:  # noqa: BLE001
                log.info("trades %s: %s", sym, exc)
                continue
            rows += [_trade_row(conn, base, quote, t) for t in trades]
        if f"{base}/USDT" in markets or f"{base}/BTC" in markets:
            non_fiat_pairs.append(base)
    rows += _fiat_rows(conn, ex, since_ms)
    created = 0
    if rows:
        created = imp.apply(conn.household_id, acc.id, rows, f"exchange:{conn.exchange}", None).created_count

    # reconcile against the exchange's reported balances
    book = Book(SessionLocal, conn.household_id, account_ids=[acc.id])
    lg = book.ledger_at(date.today())
    discrepancies, openings = [], []
    held_assets = {a.symbol[:-4].upper(): a for a in book.assets.values()
                   if a.kind == "crypto" and a.symbol and a.symbol.upper().endswith("-EUR")}
    for base in sorted(coins):
        qty = totals.get(base, ZERO)
        a = held_assets.get(base)
        held = lg.positions[a.id].quantity if a and a.id in lg.positions else ZERO
        diff = qty - held
        if abs(diff) <= TOLERANCE:
            continue
        if diff > 0:
            if a is None:
                a = Asset(household_id=conn.household_id, account_id=acc.id, kind="crypto",
                          asset_class=ASSET_KINDS["crypto"][0], name=base, symbol=f"{base}-EUR", currency="EUR",
                          price_source="yfinance", params={}, listed=True)
                SessionLocal.add(a)
                SessionLocal.flush()
            q = prices.get_quote(a.symbol, "yfinance")
            px = D(str(q["price"])) if q and q.get("price") else ZERO
            SessionLocal.add(Transaction(
                household_id=conn.household_id, account_id=acc.id, asset_id=a.id, date=date.today(),
                type="opening_balance", quantity=diff, price=px or None, amount=diff * px, currency="EUR",
                needs_review=True, external_id=f"{conn.exchange}:opening:{base}:{date.today().isoformat()}",
                description="Saldo detectado en el exchange sin historial: indica la fecha y el coste reales de "
                            "adquisición (o importa el historial) para que la fiscalidad sea correcta"))
            openings.append({"asset": base, "quantity": diff})
        else:
            discrepancies.append({"asset": base, "ledger": held, "exchange": qty, "difference": diff,
                                  "hint": "Puede ser una retirada a otro monedero tuyo (no tributa), una venta en un "
                                          "par no fiat (permuta, sí tributa) o comisiones. Clasifícalo a mano."
                                          + (" Hay pares USDT/BTC para este activo." if base in non_fiat_pairs else "")})
    cash = lg.cash_balance(acc.id)
    for ccy in sorted((FIAT & set(totals)) | {c for c, v in cash.items() if v}):
        ledger_cash, real = cash.get(ccy, ZERO), totals.get(ccy, ZERO)
        if acc.track_cash and abs(real - ledger_cash) > D("0.01"):
            discrepancies.append({"asset": ccy, "ledger": ledger_cash, "exchange": real,
                                  "difference": real - ledger_cash,
                                  "hint": "El efectivo del exchange no cuadra: registra los ingresos/retiradas que "
                                          "falten (o vincúlalos como traspasos desde tu banco)."})
    acc.params = {**(acc.params or {}), "exchange_discrepancies": jsonable_list(discrepancies),
                  "exchange_synced_at": datetime.utcnow().isoformat()}
    conn.last_sync_at = datetime.utcnow()
    conn.last_error = None
    mark_dirty(conn.household_id, min([r.date for r in rows], default=date.today()))
    SessionLocal.commit()
    return {"imported": created, "openings": openings, "discrepancies": discrepancies}


def jsonable_list(items: list[dict]) -> list[dict]:
    return [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in d.items()} for d in items]

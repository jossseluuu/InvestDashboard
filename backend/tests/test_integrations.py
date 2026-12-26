"""Exchange and bank sync with fake clients (no network): reconciliation must never invent taxable sales,
and the first bank sync must end at the bank's real balance."""

from datetime import date, datetime, timezone
from decimal import Decimal

D = Decimal


def _ms(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc).timestamp() * 1000)


class FakeExchange:
    has = {"fetchDeposits": True, "fetchWithdrawals": False}

    def fetch_balance(self):
        # 1 BTC bought, 0.599 moved to an own wallet → exchange only shows 0.4
        return {"total": {"BTC": 0.4, "EUR": 1000.0}}

    def load_markets(self):
        return {"BTC/EUR": {}}

    def fetch_my_trades(self, symbol, since=None):
        return [{"id": "t1", "timestamp": _ms(date(2025, 1, 10)), "side": "buy", "amount": 1.0, "price": 30000.0,
                 "cost": 30000.0, "fee": {"cost": 0.001, "currency": "BTC"}}]

    def fetch_deposits(self, since=None):
        return [{"id": "d1", "timestamp": _ms(date(2025, 1, 5)), "currency": "EUR", "amount": 31000.0,
                 "status": "ok", "fee": None}]


def _setup_account(client, auth, **kw):
    r = client.post("/api/accounts", json={"name": "Exchange", "type": "crypto_exchange", "country": "LT", **kw},
                    headers=auth)
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]["id"]


def test_exchange_withdrawal_is_not_a_disposal(client, auth, app):
    acc_id = _setup_account(client, auth)
    with app.app_context():
        from db import SessionLocal
        from models import ExchangeConnection, Transaction, User
        from services import integrations as integ
        from services import tax_service as ts
        u = SessionLocal.query(User).one()
        conn = ExchangeConnection(household_id=u.household_id, exchange="kraken", account_id=acc_id,
                                  api_key="k", api_secret="s")
        SessionLocal.add(conn)
        SessionLocal.commit()
        res = integ.sync_exchange(conn, client=FakeExchange())
        assert res["imported"] == 2                       # deposit + buy
        assert not res["openings"]
        btc = [d for d in res["discrepancies"] if d["asset"] == "BTC"]
        assert len(btc) == 1 and D(str(btc[0]["difference"])) == D("-0.599")
        assert not [d for d in res["discrepancies"] if d["asset"] == "EUR"]   # cash reconciles
        sells = SessionLocal.query(Transaction).filter(Transaction.type == "sell").count()
        assert sells == 0
        rep = ts.year_report(u, 2025)
        assert rep["disposals"] == []
        # idempotent: second run imports nothing new and still writes no sale
        res2 = integ.sync_exchange(conn, client=FakeExchange())
        assert res2["imported"] == 0
        assert SessionLocal.query(Transaction).filter(Transaction.type == "sell").count() == 0


def test_exchange_unknown_balance_becomes_reviewable_opening(client, auth, app):
    acc_id = _setup_account(client, auth)

    class Only(FakeExchange):
        has = {}

        def fetch_balance(self):
            return {"total": {"ETH": 2.0}}

        def fetch_my_trades(self, symbol, since=None):
            return []

    with app.app_context():
        from db import SessionLocal
        from models import ExchangeConnection, Transaction, User
        from services import integrations as integ
        u = SessionLocal.query(User).one()
        conn = ExchangeConnection(household_id=u.household_id, exchange="kraken", account_id=acc_id,
                                  api_key="k", api_secret="s")
        SessionLocal.add(conn)
        SessionLocal.commit()
        res = integ.sync_exchange(conn, client=Only())
        assert res["openings"] and D(str(res["openings"][0]["quantity"])) == D("2")
        tx = SessionLocal.query(Transaction).filter(Transaction.type == "opening_balance").one()
        assert tx.needs_review


def test_first_bank_sync_matches_real_balance(client, auth, app, monkeypatch):
    r = client.post("/api/accounts", json={"name": "Banco PSD2", "type": "checking"}, headers=auth)
    acc_id = r.get_json()["data"]["id"]

    class FakeBank:
        def transactions(self, ext, since):
            return ["x"]

        def to_rows(self, txs):
            from services.importers import ParsedRow
            return [ParsedRow(date=date(2025, 3, 1), type="income", amount=D("1000"), external_id="b1"),
                    ParsedRow(date=date(2025, 3, 2), type="expense", amount=D("200"), external_id="b2")]

        def balance(self, ext):
            return D("2500")

    with app.app_context():
        from db import SessionLocal
        from models import BankConnection, User
        from services import integrations as integ
        monkeypatch.setattr(integ, "provider", lambda name: FakeBank())
        u = SessionLocal.query(User).one()
        conn = BankConnection(household_id=u.household_id, provider="enable_banking", institution_id="X",
                              status="linked", account_map={"ext1": acc_id})
        SessionLocal.add(conn)
        SessionLocal.commit()
        res = integ.sync_bank(conn)
        assert res["ext1"]["opening_balance"] == "1700"
        integ.sync_bank(conn)   # second sync: dedupe, no second opening balance
    nw = client.get("/api/dashboard", headers=auth).get_json()["data"]["summary"]["net_worth"]
    assert D(str(nw)) == D("2500")

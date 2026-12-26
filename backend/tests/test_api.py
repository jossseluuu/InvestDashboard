"""HTTP API tests: auth, household isolation, ledger, transfers, imports, backup/restore, tax, reports, assistant."""

import io
import json
from decimal import Decimal

D = Decimal


def j(r):
    body = r.get_json()
    assert body is not None, r.data[:200]
    return body


def _acc(client, auth, **kw):
    payload = {"name": "Cuenta", "type": "checking", "currency": "EUR"} | kw
    r = client.post("/api/accounts", json=payload, headers=auth)
    assert r.status_code == 201, j(r)
    return j(r)["data"]


def _net_worth(client, auth):
    r = client.get("/api/dashboard", headers=auth)
    assert r.status_code == 200, j(r)
    return D(str(j(r)["data"]["summary"]["net_worth"]))


def _second_user(client, email, password):
    from config import Config
    Config.ALLOW_REGISTRATION = True
    try:
        r = client.post("/api/auth/register", json={"email": email, "password": password})
    finally:
        Config.ALLOW_REGISTRATION = False
    assert r.status_code == 201, j(r)
    return {"Authorization": f"Bearer {j(r)['data']['token']}"}


# ── auth & security ─────────────────────────────────────────────────────────

def test_api_requires_auth(client):
    assert client.get("/api/accounts").status_code == 401
    assert client.get("/api/health").status_code == 200


def test_weak_password_rejected(client):
    r = client.post("/api/auth/register", json={"email": "a@b.es", "password": "short"})
    assert r.status_code == 400


def test_login_and_lockout(client, auth):
    bad = {"email": "test@example.com", "password": "wrong-password-1"}
    for _ in range(5):
        assert client.post("/api/auth/login", json=bad).status_code in (401, 423)
    good = {"email": "test@example.com", "password": "Sup3r-secret-pw"}
    assert client.post("/api/auth/login", json=good).status_code == 423  # locked after 5 failures


def test_registration_closed_after_first_user(client, auth):
    r = client.post("/api/auth/register", json={"email": "other@example.com", "password": "Another-g00d-pw"})
    assert r.status_code == 403


def test_household_isolation(client, auth):
    acc = _acc(client, auth, name="Privada", opening_balance="1000")
    other = _second_user(client, "intruder@example.com", "Intrud3r-pw-xx")
    assert client.get(f"/api/accounts/{acc['id']}", headers=other).status_code == 404
    assert client.delete(f"/api/accounts/{acc['id']}", headers=other).status_code == 404
    assert client.post("/api/transactions", json={"account_id": acc["id"], "type": "deposit", "amount": "5",
                                                  "date": "2025-01-01"}, headers=other).status_code == 404
    assert j(client.get("/api/accounts", headers=other))["data"] == []


def test_secrets_never_serialised(client, auth):
    acc = _acc(client, auth, iban="ES9121000418450200051332")
    raw = json.dumps(j(client.get(f"/api/accounts/{acc['id']}", headers=auth)))
    assert "ES9121000418450200051332" not in raw


# ── ledger ───────────────────────────────────────────────────────────────────

def test_internal_transfer_keeps_net_worth(client, auth):
    a = _acc(client, auth, name="Corriente", opening_balance="5000", opening_date="2025-01-01")
    _acc(client, auth, name="Remunerada", type="savings")
    b_id = [x for x in j(client.get("/api/accounts", headers=auth))["data"] if x["name"] == "Remunerada"][0]["id"]
    before = _net_worth(client, auth)
    assert before == D("5000")
    r = client.post("/api/transactions/transfer", json={"from_account_id": a["id"], "to_account_id": b_id,
                                                        "amount": "2000", "date": "2025-02-01"}, headers=auth)
    assert r.status_code == 201
    assert _net_worth(client, auth) == before
    accs = {x["name"]: x for x in j(client.get("/api/accounts", headers=auth))["data"]}
    assert D(str(accs["Remunerada"]["value_base"])) == D("2000")


def test_manual_asset_and_loan(client, auth):
    acc = _acc(client, auth, name="Bróker", type="broker", opening_balance="10000", opening_date="2025-01-01")
    r = client.post("/api/assets", json={"account_id": acc["id"], "kind": "stock", "name": "Acción ficticia",
                                         "currency": "EUR", "initial": {"date": "2025-01-02", "quantity": "10",
                                                                        "price": "100", "from_cash": True},
                                         "valuation": {"date": "2025-01-03", "value": "120", "is_unit_price": True}}, headers=auth)
    assert r.status_code == 201, j(r)
    nw = _net_worth(client, auth)
    assert nw == D("10200"), nw  # cash 9000 + 10 × 120
    loan_acc = _acc(client, auth, name="Hipoteca", type="loan")
    r = client.post("/api/assets", json={"account_id": loan_acc["id"], "kind": "mortgage", "name": "Hipoteca ficticia",
                                         "params": {"annual_rate": "3", "term_months": 300, "start_date": "2025-01-01"},
                                         "initial": {"date": "2025-01-01", "amount": "100000"}}, headers=auth)
    assert r.status_code == 201, j(r)
    assert _net_worth(client, auth) < D("10200")


def test_negative_amount_rejected(client, auth):
    a = _acc(client, auth)
    r = client.post("/api/transactions", json={"account_id": a["id"], "type": "expense", "amount": "-5",
                                               "date": "2025-01-01"}, headers=auth)
    assert r.status_code == 400


# ── imports ──────────────────────────────────────────────────────────────────

def _n43() -> bytes:
    def pad(s, n):
        return s.ljust(n)[:n]
    head = pad("11" + "2100" + "0418" + "0200051332" + "250101" + "250131" + "2" + "00000000010000" + "978", 80)
    mov1 = pad("22" + "    " + "0418" + "250110" + "250110" + "02" + "000" + "2" + "00000000150000" + "0000000001"
               + pad("NOMINA", 12) + pad("EMPRESA FICTICIA SA", 16), 80)
    mov2 = pad("22" + "    " + "0418" + "250115" + "250115" + "12" + "000" + "1" + "00000000004550" + "0000000002"
               + pad("RECIBO", 12) + pad("SUPERMERCADO", 16), 80)
    return "\r\n".join([head, mov1, mov2, pad("33", 80), pad("88", 80)]).encode("latin-1")


def test_norma43_import_dedupe_and_undo(client, auth):
    acc = _acc(client, auth, name="Banco")

    def form():
        return {"account_id": str(acc["id"]), "format": "norma43", "file": (io.BytesIO(_n43()), "extracto.n43")}
    r = client.post("/api/imports/preview", data=form(), headers=auth, content_type="multipart/form-data")
    assert r.status_code == 200, j(r)
    r = client.post("/api/imports/apply", data=form(), headers=auth, content_type="multipart/form-data")
    assert r.status_code in (200, 201), j(r)
    batch = j(r)["data"]
    assert batch["created_count"] == 3  # opening balance + 2 movements
    r = client.post("/api/imports/apply", data=form(), headers=auth, content_type="multipart/form-data")
    assert j(r)["data"]["created_count"] == 0  # duplicates skipped
    assert _net_worth(client, auth) == D("100") + D("1500") - D("45.50")  # initial balance from record 11
    assert client.post(f"/api/imports/batches/{batch['id']}/undo", headers=auth).status_code == 200
    assert _net_worth(client, auth) == D("0")


def test_backup_restore_roundtrip(client, auth):
    a = _acc(client, auth, name="Corriente", opening_balance="1234.56", opening_date="2025-01-01")
    client.post("/api/transactions", json={"account_id": a["id"], "type": "expense", "amount": "34.56",
                                           "date": "2025-03-01", "description": "Gasto"}, headers=auth)
    backup = client.get("/api/imports/backup", headers=auth)
    assert backup.status_code == 200
    other = _second_user(client, "nuevo@example.com", "Nuev0-hogar-pw")
    r = client.post("/api/imports/restore", headers=other, content_type="multipart/form-data",
                    data={"file": (io.BytesIO(backup.data), "backup.json")})
    assert r.status_code == 200, j(r)
    assert _net_worth(client, other) == D("1200.00")
    r = client.post("/api/imports/restore", headers=other, content_type="multipart/form-data",
                    data={"file": (io.BytesIO(backup.data), "backup.json")})
    assert r.status_code == 409  # restoring into a non-empty household is refused


# ── tax & reports ────────────────────────────────────────────────────────────

def _fixture_portfolio(client, auth):
    acc = _acc(client, auth, name="Bróker ES", type="broker", opening_balance="20000", opening_date="2024-01-01")
    r = client.post("/api/assets", json={"account_id": acc["id"], "kind": "stock", "name": "Valor ficticio",
                                         "isin": "ES0000000001", "currency": "EUR",
                                         "initial": {"date": "2024-02-01", "quantity": "100", "price": "50",
                                                     "from_cash": True}}, headers=auth)
    assert r.status_code == 201, j(r)
    asset = j(r)["data"]
    for tx in ({"type": "sell", "quantity": "40", "price": "60", "date": "2025-03-01"},
               {"type": "dividend", "amount": "100", "tax_withheld": "19", "date": "2025-06-01"}):
        r = client.post("/api/transactions", json={"account_id": acc["id"], "asset_id": asset["id"], **tx},
                        headers=auth)
        assert r.status_code == 201, j(r)
    return acc, asset


def test_tax_report_and_exports(client, auth):
    _fixture_portfolio(client, auth)
    r = client.get("/api/tax/report?year=2025", headers=auth)
    assert r.status_code == 200, j(r)
    rep = j(r)["data"]
    assert D(str(rep["gp"]["net"])) == D("400")       # 40 × (60 − 50)
    assert D(str(rep["rcm"]["dividends"])) == D("100")
    assert D(str(rep["withholdings"])) == D("19")
    csv = client.get("/api/tax/export.csv?year=2025", headers=auth)
    assert csv.status_code == 200 and "TRANSMISIONES" in csv.data.decode("utf-8-sig")
    pdf = client.get("/api/reports/tax.pdf?year=2025", headers=auth)
    assert pdf.status_code == 200 and pdf.data[:4] == b"%PDF", pdf.data[:300]
    for path in ("/api/tax/models?year=2025", "/api/tax/wealth?year=2025", "/api/tax/checklist?year=2025",
                 "/api/tax/renta?year=2025"):
        assert client.get(path, headers=auth).status_code == 200, path


def test_wealth_pdf_and_views(client, auth):
    _fixture_portfolio(client, auth)
    pdf = client.get("/api/reports/wealth.pdf?period=year&year=2025", headers=auth)
    assert pdf.status_code == 200 and pdf.data[:4] == b"%PDF", pdf.data[:300]
    for path in ("/api/holdings", "/api/performance", "/api/income", "/api/calendar",
                 "/api/analysis/fees", "/api/analysis/exposure", "/api/planning/goals", "/api/planning/rebalance", "/api/planning/defaults", "/api/planning/emergency", "/api/planning/dca", "/api/budget/budgets", "/api/analysis/lookthrough", "/api/tax/years",
                 "/api/budget/cashflow", "/api/alerts", "/api/banking/providers", "/api/exchanges"):
        r = client.get(path, headers=auth)
        assert r.status_code == 200, (path, r.status_code, r.data[:300])


# ── assistant (opt-in) ───────────────────────────────────────────────────────

def test_assistant_disabled_by_default(client, auth):
    st = j(client.get("/api/assistant/status", headers=auth))["data"]
    assert st["enabled"] is False
    r = client.post("/api/assistant/chat", json={"messages": [{"role": "user", "content": "¿Cuánto tengo?"}]},
                    headers=auth)
    assert r.status_code == 400


def test_assistant_tools_are_scoped(client, auth, app):
    """Tools run locally without calling the API."""
    _fixture_portfolio(client, auth)
    with app.app_context():
        from db import SessionLocal
        from models import User
        from services import assistant as asst
        u = SessionLocal.query(User).filter_by(email="test@example.com").one()
        out = json.loads(asst.run_tool("get_net_worth_summary", {"view": "household"}, u))
        assert D(str(out["net_worth"])) > 0
        tax = json.loads(asst.run_tool("get_tax_report", {"year": 2025}, u))
        assert D(str(tax["gp"]["net"])) == D("400")


# ── v1 migration (real upgrade path; schema copied from v1 backend/database.py) ──

V1_DDL = """
CREATE TABLE assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
    quantity REAL NOT NULL CHECK(quantity > 0), avg_cost REAL NOT NULL CHECK(avg_cost > 0),
    currency TEXT NOT NULL DEFAULT 'USD', asset_type TEXT NOT NULL DEFAULT 'stock'
        CHECK(asset_type IN ('stock', 'etf', 'crypto')),
    input_mode TEXT NOT NULL DEFAULT 'units' CHECK(input_mode IN ('units', 'amount')),
    amount_invested REAL NOT NULL DEFAULT 0, purchase_date DATE, notes TEXT,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP);
"""


def test_migrate_v1(client, auth, tmp_path):
    import sqlite3
    legacy = tmp_path / "v1.db"
    con = sqlite3.connect(legacy)
    con.executescript(V1_DDL)
    con.executemany("INSERT INTO assets (ticker, name, quantity, avg_cost, currency, asset_type, input_mode, "
                    "amount_invested, purchase_date, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)", [
                        ("FAKE1", "Ficticia Uno", 10, 50, "EUR", "stock", "units", 0, "2023-05-02", "2023-05-02"),
                        ("FAKE2.DE", "ETF ficticio", 4.5, 100, "EUR", "etf", "amount", 450, None, "2024-01-10"),
                        ("BTC-EUR", "Bitcoin", 0.01, 30000, "EUR", "crypto", "units", 0, "2024-02-01", "2024-02-01")])
    con.commit()
    con.close()
    r = client.post("/api/imports/migrate-v1", headers=auth, content_type="multipart/form-data",
                    data={"file": (io.BytesIO(legacy.read_bytes()), "investdashboard.db")})
    assert r.status_code == 201, j(r)
    res = j(r)["data"]
    assert res["assets"] == 3 and res["needs_review"] == 1
    assets = {a["symbol"]: a for a in j(client.get("/api/assets", headers=auth))["data"]}
    assert set(assets) == {"FAKE1", "FAKE2.DE", "BTC-EUR"}
    assert assets["FAKE2.DE"]["needs_review"] is True
    # untracked-cash account: positions only, valued at cost offline → 500 + 450 + 300
    assert _net_worth(client, auth) == D("1250")
    batches = j(client.get("/api/imports/batches", headers=auth))["data"]
    assert batches[0]["filename"] == "investdashboard.db"


def test_assistant_without_credentials_is_clean_error(client, auth, monkeypatch):
    """No network: the SDK client constructor is stubbed to fail the way it does without credentials."""
    import anthropic

    def no_credentials(*a, **kw):
        raise anthropic.AnthropicError("Could not resolve authentication method")
    monkeypatch.setattr(anthropic, "Anthropic", no_credentials)
    assert client.put("/api/assistant/consent", json={"enabled": True}, headers=auth).status_code == 200
    r = client.post("/api/assistant/chat", json={"messages": [{"role": "user", "content": "Hola"}]}, headers=auth)
    assert r.status_code == 400 and "no está configurado" in j(r)["error"]


def test_own_account_transfer_detection(client, auth):
    a = _acc(client, auth, name="Banco A", opening_balance="1000", opening_date="2025-01-01")
    b = _acc(client, auth, name="Banco B")
    client.post("/api/transactions", json={"account_id": a["id"], "type": "expense", "amount": "300",
                                           "date": "2025-02-01", "description": "MOVIMIENTO 0001"}, headers=auth)
    client.post("/api/transactions", json={"account_id": b["id"], "type": "income", "amount": "300",
                                           "date": "2025-02-02", "description": "MOVIMIENTO 0002"}, headers=auth)
    before = j(client.get("/api/budget/cashflow?from=2025-01-01&to=2025-12-31", headers=auth))["data"]
    assert D(str(before["total_income"])) == D("300")
    sug = j(client.get("/api/budget/transfer-suggestions", headers=auth))["data"]
    assert len(sug) == 1
    r = client.post("/api/budget/link-transfer", json={"out_id": sug[0]["out"]["id"], "in_id": sug[0]["in"]["id"]},
                    headers=auth)
    assert r.status_code == 200, j(r)
    after = j(client.get("/api/budget/cashflow?from=2025-01-01&to=2025-12-31", headers=auth))["data"]
    assert D(str(after["total_income"])) == D("0") and D(str(after["total_expense"])) == D("0")
    assert _net_worth(client, auth) == D("1000")
    assert j(client.get("/api/budget/transfer-suggestions", headers=auth))["data"] == []


# ── session regressions ─────────────────────────────────────────────────────

def test_alert_params_are_validated(client, auth):
    r = client.post("/api/alerts", json={"kind": "net_worth_below", "params": {"price": 1000}}, headers=auth)
    assert r.status_code == 400 and "threshold" in j(r)["error"]
    r = client.post("/api/alerts", json={"kind": "price_above", "params": {"threshold": 10}}, headers=auth)
    assert r.status_code == 400  # needs an asset
    r = client.post("/api/alerts", json={"kind": "maturity", "params": {"days_before": "x"}}, headers=auth)
    assert r.status_code == 400
    r = client.post("/api/alerts", json={"kind": "net_worth_below", "params": {"threshold": "50000"}}, headers=auth)
    assert r.status_code == 201, j(r)


def test_wrong_current_password_is_400_not_401(client, auth):
    # The SPA logs out on any 401, so a typo in the current password must not end the session.
    r = client.post("/api/auth/password", json={"current_password": "nope-nope-nope", "new_password": "N3w-strong-pass"},
                    headers=auth)
    assert r.status_code == 400
    assert client.get("/api/auth/me", headers=auth).status_code == 200

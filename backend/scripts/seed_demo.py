"""Create a FICTIONAL demo household in a separate database, covering every account and asset type.

    python scripts/seed_demo.py            # → backend/data/demo/investdashboard_v2.db
    DATA_DIR=data/demo python app.py       # run the app against it; log in with the credentials printed

Everything goes through the public API (same validation as the UI). All names, amounts and entities are
invented; tickers of real public ETFs/indices are used only so that price charts can load when online.
"""

from __future__ import annotations

import os
import random
import sys
from datetime import date, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("ENABLE_SCHEDULER", "0")
os.environ["DATA_DIR"] = os.environ.get("DEMO_DATA_DIR", str(BACKEND / "data" / "demo"))

EMAIL, PASSWORD = "demo@ejemplo.test", "Demo-ficticio-2025"
TODAY = date.today()
START = date(TODAY.year - 2, 1, 1)
rnd = random.Random(42)


def month_iter(start: date, end: date):
    d = start.replace(day=1)
    while d <= end:
        yield d
        d = date(d.year + d.month // 12, d.month % 12 + 1, 1)


def main() -> None:
    db_file = Path(os.environ["DATA_DIR"]) / "investdashboard_v2.db"
    if db_file.exists():
        sys.exit(f"Ya existe {db_file}. Bórralo antes si quieres regenerar la demo.")
    from app import create_app
    app = create_app()
    c = app.test_client()
    r = c.post("/api/auth/register", json={"email": EMAIL, "password": PASSWORD, "display_name": "Persona Demo",
                                           "household_name": "Hogar Demo (ficticio)"})
    assert r.status_code == 201, r.get_json()
    h = {"Authorization": f"Bearer {r.get_json()['data']['token']}"}

    def post(path, payload, expect=(200, 201)):
        resp = c.post(path, json=payload, headers=h)
        assert resp.status_code in expect, (path, resp.get_json())
        return resp.get_json()["data"]

    def put(path, payload):
        resp = c.put(path, json=payload, headers=h)
        assert resp.status_code == 200, (path, resp.get_json())
        return resp.get_json()["data"]

    def acc(**kw):
        return post("/api/accounts", kw)["id"]

    def asset(**kw):
        return post("/api/assets", kw)["id"]

    def tx(**kw):
        return post("/api/transactions", kw)

    def before_today(d: date) -> date:
        return d if d < TODAY else TODAY - timedelta(days=1)

    put("/api/auth/household", {"settings": {"monthly_expenses": 2100, "emergency_months": 6}})

    # ── cash accounts ─────────────────────────────────────────────────────────
    corriente = acc(name="Cuenta nómina", type="checking", institution="Banco Ficticio", country="ES",
                    opening_balance="6500", opening_date=START.isoformat(), iban="ES7620770024003102575766")
    remunerada = acc(name="Cuenta remunerada", type="savings", institution="Neobanco Imaginario", country="DE",
                     opening_balance="12000", opening_date=START.isoformat(), params={"tae": 2.5})
    tarjeta = acc(name="Tarjeta de crédito", type="credit_card", institution="Banco Ficticio", track_cash=False)
    expenses = [("SUPERMERCADO EJEMPLO", 380), ("ELECTRICIDAD INVENTADA", 75), ("GASOLINERA FICTICIA", 120),
                ("RESTAURANTE DEMO", 140), ("STREAMING DEMO", 15), ("FARMACIA EJEMPLO", 30), ("GIMNASIO DEMO", 45),
                ("CUOTA HIPOTECA BANCO FICTICIO", 820)]
    for m in month_iter(START, TODAY - timedelta(days=1)):
        tx(account_id=corriente, type="income", amount="3200", date=before_today(m.replace(day=28)).isoformat(),
           description="NOMINA EMPRESA FICTICIA SL", counterparty="Empresa Ficticia SL")
        for desc, base in expenses:
            d = m.replace(day=rnd.randint(2, 26))
            if d >= TODAY:
                continue
            tx(account_id=corriente, type="expense", amount=f"{base * rnd.uniform(0.85, 1.2):.2f}",
               date=d.isoformat(), description=desc)
        if m > START and m < TODAY:
            gross = 12000 * 0.025 / 12
            tx(account_id=remunerada, type="interest", amount=f"{gross:.2f}", tax_withheld=f"{gross * 0.19:.2f}",
               date=m.isoformat(), description="Intereses mensuales")
    post("/api/transactions/transfer", {"from_account_id": corriente, "to_account_id": remunerada, "amount": "3000",
                                        "date": (START + timedelta(days=200)).isoformat()})

    # ── fixed income ──────────────────────────────────────────────────────────
    banco = acc(name="Depósitos y Tesoro", type="broker", institution="Banco Ficticio", country="ES",
                opening_balance="30000", opening_date=START.isoformat())
    asset(account_id=banco, kind="deposit", name="Depósito 12 meses (ficticio)", currency="EUR",
          params={"tae": 3.1, "start_date": (TODAY - timedelta(days=150)).isoformat(),
                  "maturity_date": (TODAY + timedelta(days=215)).isoformat(), "payout": "maturity"},
          initial={"date": (TODAY - timedelta(days=150)).isoformat(), "amount": "10000", "from_cash": True})
    asset(account_id=banco, kind="bill", name="Letras del Tesoro 12m (demo)", currency="EUR",
          params={"face_value": 1000, "maturity_date": (TODAY + timedelta(days=40)).isoformat()},
          initial={"date": (TODAY - timedelta(days=325)).isoformat(), "quantity": "5", "price": "972.40",
                   "from_cash": True})
    bono = asset(account_id=banco, kind="bond", name="Bono del Estado 3a (demo)", currency="EUR",
                 params={"face_value": 1000, "coupon_rate": 2.8, "frequency": 1, "quote_pct": True,
                         "maturity_date": date(TODAY.year + 2, 7, 30).isoformat()},
                 initial={"date": date(TODAY.year - 1, 7, 30).isoformat(), "quantity": "5", "price": "990",
                          "from_cash": True})
    coupon_day = date(TODAY.year, 7, 30) if date(TODAY.year, 7, 30) < TODAY else date(TODAY.year - 1, 7, 31)
    tx(account_id=banco, asset_id=bono, type="coupon", amount="140", tax_withheld="26.60",
       date=coupon_day.isoformat(), description="Cupón anual")

    # ── equities, ETFs, funds ─────────────────────────────────────────────────
    broker = acc(name="Bróker internacional", type="broker", institution="Bróker Imaginario", country="IE",
                 opening_balance="25000", opening_date=START.isoformat())
    etf = asset(account_id=broker, kind="etf", name="ETF MSCI World (demo)", symbol="IWDA.AS",
                isin="IE00B4L5Y983", currency="EUR", ter="0.20", country="IE", region="Global",
                initial={"date": (START + timedelta(days=10)).isoformat(), "quantity": "120", "price": "82.50",
                         "fee": "2", "from_cash": True})
    post(f"/api/assets/{etf}/valuations", {"date": (TODAY - timedelta(days=3)).isoformat(), "value": "104.20",
                                            "is_unit_price": True})
    us = asset(account_id=broker, kind="stock", name="Acción EE. UU. (demo)", symbol="AAPL",
               isin="US0378331005", currency="USD", country="US", sector="Technology",
               initial={"date": (START + timedelta(days=40)).isoformat(), "quantity": "15", "price": "185",
                        "fee": "1", "fx_rate": "0.92", "from_cash": True})
    post(f"/api/assets/{us}/valuations", {"date": (TODAY - timedelta(days=3)).isoformat(), "value": "230",
                                           "is_unit_price": True})
    tx(account_id=broker, asset_id=us, type="dividend", amount="3.75", currency="USD", tax_withheld_foreign="0.56",
       source_country="US", fx_rate="0.92", date=(TODAY - timedelta(days=60)).isoformat())
    es = asset(account_id=broker, kind="stock", name="Acción española (demo)", isin="ES0000000002",
               currency="EUR", country="ES", sector="Financials",
               initial={"date": (START + timedelta(days=20)).isoformat(), "quantity": "300", "price": "9.10",
                        "from_cash": True})
    post(f"/api/assets/{es}/valuations", {"date": (TODAY - timedelta(days=3)).isoformat(), "value": "11.40",
                                           "is_unit_price": True})
    tx(account_id=broker, asset_id=es, type="sell", quantity="100", price="10.80", fee="3",
       date=date(TODAY.year - 1, 10, 15).isoformat())
    tx(account_id=broker, asset_id=es, type="dividend", amount="45", tax_withheld="8.55",
       date=date(TODAY.year - 1, 6, 1).isoformat())

    fondos = acc(name="Plataforma de fondos", type="fund_platform", institution="Gestora Imaginaria",
                 country="ES", opening_balance="15000", opening_date=START.isoformat())
    fondo = asset(account_id=fondos, kind="fund", name="Fondo indexado global (demo)", isin="IE0000000003",
                  currency="EUR", ter="0.15",
                  initial={"date": (START + timedelta(days=5)).isoformat(), "quantity": "600", "price": "20",
                           "from_cash": True})
    for m in month_iter(START + timedelta(days=35), TODAY - timedelta(days=5)):
        nav = 20 * (1 + 0.006) ** ((m - START).days / 30)
        post(f"/api/assets/{fondo}/valuations", {"date": m.isoformat(), "value": f"{nav:.4f}",
                                                  "is_unit_price": True})
    post("/api/planning/dca", {"asset_id": fondo, "account_id": fondos, "amount": "300", "frequency": "monthly",
                               "day": 5, "start_date": START.isoformat()})

    # ── pension, crypto, gold ─────────────────────────────────────────────────
    pension = acc(name="Plan de pensiones", type="pension", institution="Aseguradora Imaginaria", country="ES")
    plan = asset(account_id=pension, kind="pension", name="Plan de pensiones RV (demo)", currency="EUR",
                 initial={"date": START.isoformat(), "amount": "8000", "type": "contribution"})
    for y in range(START.year, TODAY.year + 1):
        if date(y, 12, 15) < TODAY:
            tx(account_id=pension, asset_id=plan, type="contribution", amount="1500", date=date(y, 12, 15).isoformat())
    post(f"/api/assets/{plan}/valuations", {"date": (TODAY - timedelta(days=20)).isoformat(), "value": "14250"})

    exch = acc(name="Exchange cripto", type="crypto_exchange", institution="Exchange Ficticio", country="LT",
               opening_balance="5000", opening_date=START.isoformat())
    btc = asset(account_id=exch, kind="crypto", name="Bitcoin", symbol="BTC-EUR", currency="EUR",
                initial={"date": (START + timedelta(days=60)).isoformat(), "quantity": "0.08", "price": "38000",
                         "fee": "5", "from_cash": True})
    post(f"/api/assets/{btc}/valuations", {"date": (TODAY - timedelta(days=2)).isoformat(), "value": "85000",
                                            "is_unit_price": True})
    tx(account_id=exch, asset_id=btc, type="sell", quantity="0.02", price="60000", fee="3",
       date=date(TODAY.year - 1, 3, 10).isoformat())
    caja = acc(name="Caja fuerte", type="other", country="ES", track_cash=False)
    asset(account_id=caja, kind="commodity", name="Oro físico 50 g (demo)", currency="EUR",
          initial={"date": (START + timedelta(days=90)).isoformat(), "amount": "3100"},
          valuation={"date": (TODAY - timedelta(days=10)).isoformat(), "value": "5200"})

    # ── real estate, vehicles, other, debts ───────────────────────────────────
    casa = acc(name="Vivienda", type="real_estate", country="ES")
    asset(account_id=casa, kind="real_estate", name="Vivienda habitual (ficticia)", currency="EUR",
          params={"is_habitual": True, "cadastral_value": 95000},
          initial={"date": date(TODAY.year - 6, 5, 1).isoformat(), "amount": "240000"},
          valuation={"date": (TODAY - timedelta(days=90)).isoformat(), "value": "285000"})
    prestamos = acc(name="Préstamos", type="loan", institution="Banco Ficticio", country="ES")
    asset(account_id=prestamos, kind="mortgage", name="Hipoteca vivienda (ficticia)", currency="EUR",
          params={"principal": "190000", "annual_rate": "2.1", "term_months": 300,
                  "start_date": date(TODAY.year - 6, 5, 1).isoformat(),
                  "rate_changes": [{"date": date(TODAY.year - 2, 5, 1).isoformat(), "rate": 3.4}]})
    asset(account_id=prestamos, kind="loan", name="Préstamo coche (ficticio)", currency="EUR",
          params={"principal": "18000", "annual_rate": "6.5", "term_months": 60,
                  "start_date": date(TODAY.year - 1, 2, 1).isoformat()})
    asset(account_id=casa, kind="vehicle", name="Coche (ficticio)", currency="EUR", params={"depreciation_pct": 15},
          valuation={"date": date(TODAY.year - 1, 2, 1).isoformat(), "value": "21000"})
    otros = acc(name="Otros bienes", type="other", country="ES", track_cash=False)
    asset(account_id=otros, kind="collectible", name="Colección de relojes (ficticia)", currency="EUR",
          valuation={"date": (TODAY - timedelta(days=200)).isoformat(), "value": "4200"})
    asset(account_id=otros, kind="private_equity", name="Participación startup (ficticia)", currency="EUR",
          initial={"date": date(TODAY.year - 1, 9, 1).isoformat(), "amount": "2500"},
          valuation={"date": date(TODAY.year - 1, 9, 1).isoformat(), "value": "2500"})
    asset(account_id=otros, kind="loan_given", name="Préstamo a familiar (ficticio)", currency="EUR",
          initial={"date": date(TODAY.year - 1, 4, 1).isoformat(), "amount": "3000"},
          valuation={"date": date(TODAY.year - 1, 4, 1).isoformat(), "value": "3000"})
    asset(account_id=otros, kind="insurance", name="Seguro de vida-ahorro (ficticio)", currency="EUR",
          initial={"date": date(TODAY.year - 3, 1, 1).isoformat(), "amount": "6000"},
          valuation={"date": (TODAY - timedelta(days=30)).isoformat(), "value": "6600"})
    asset(account_id=tarjeta, kind="credit_card_debt", name="Saldo tarjeta (ficticio)", currency="EUR",
          valuation={"date": (TODAY - timedelta(days=5)).isoformat(), "value": "640"})

    # ── planning, budget, alerts ──────────────────────────────────────────────
    post("/api/planning/goals", {"name": "Fondo de emergencia", "target_amount": "13000",
                                 "target_date": date(TODAY.year + 1, 6, 30).isoformat(), "account_ids": [remunerada]})
    post("/api/planning/goals", {"name": "Independencia financiera", "target_amount": "750000",
                                 "target_date": date(TODAY.year + 20, 1, 1).isoformat()})
    put("/api/planning/targets", {"dimension": "asset_class", "targets": [
        {"key": "equity", "target_pct": 50}, {"key": "fixed_income", "target_pct": 20},
        {"key": "cash", "target_pct": 20}, {"key": "crypto", "target_pct": 5}, {"key": "commodity", "target_pct": 5}]})
    cats = {x["name"]: x["id"] for x in c.get("/api/budget/categories", headers=h).get_json()["data"]}
    for name, amount in (("Supermercado", 400), ("Restaurantes", 150), ("Transporte", 150)):
        if name in cats:
            put("/api/budget/budgets", {"category_id": cats[name], "amount": str(amount)})
    post("/api/alerts", {"kind": "net_worth_below", "params": {"threshold": 150000}})
    post("/api/alerts", {"kind": "price_below", "asset_id": btc, "params": {"threshold": 50000}})
    post("/api/alerts", {"kind": "maturity", "params": {"days_before": 30}})
    c.post("/api/budget/recategorize", headers=h)
    c.post("/api/snapshots/rebuild", headers=h)

    s = c.get("/api/dashboard", headers=h).get_json()["data"]["summary"]
    print(f"Demo creada en {db_file}")
    print(f"  usuario: {EMAIL}  contraseña: {PASSWORD}")
    print(f"  patrimonio neto: {float(s['net_worth']):,.2f} {s['base']}  (activos {float(s['assets_total']):,.2f}, "
          f"deudas {float(s['liabilities_total']):,.2f})")


if __name__ == "__main__":
    main()

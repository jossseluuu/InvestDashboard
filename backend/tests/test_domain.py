"""Golden tests for the pure calculation engine."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

import pytest

from domain import fixed_income as fi
from domain.analytics import compound_projection, emergency_fund, fire_plan, max_drawdown, monte_carlo, rebalance
from domain.ledger import AccountInfo, AssetInfo, Ledger
from domain.loans import amortization_schedule, french_payment, outstanding_at
from domain.money import D
from domain.returns import period_returns, twr_index, xirr


@dataclass
class Tx:
    id: int
    account_id: int
    date: date
    type: str
    amount: Decimal
    asset_id: int | None = None
    quantity: Decimal | None = None
    fee: Decimal = Decimal(0)
    currency: str = "EUR"
    tax_withheld: Decimal = Decimal(0)
    tax_withheld_foreign: Decimal = Decimal(0)
    fx_rate: Decimal | None = None
    link_id: str | None = None


def fx_const(rates):
    return lambda ccy, d: D(rates[ccy])


def make_ledger(track=True):
    accounts = [AccountInfo(1, "EUR", track), AccountInfo(2, "EUR", True)]
    assets = [AssetInfo(10, 1, "EUR", "stock", "equity"), AssetInfo(11, 1, "USD", "stock", "equity")]
    return Ledger(accounts, assets, fx_const({"USD": "0.9"}))


def test_buy_reduces_tracked_cash_and_no_external_flow():
    lg = make_ledger(True)
    lg.apply_all([
        Tx(1, 1, date(2024, 1, 1), "deposit", D(1000)),
        Tx(2, 1, date(2024, 1, 2), "buy", D(500), asset_id=10, quantity=D(5), fee=D(2)),
    ])
    assert lg.cash[(1, "EUR")] == D(498)
    assert lg.positions[10].quantity == 5
    assert lg.positions[10].cost == D(502)
    assert sum(f for _, f in lg.flows) == D(1000)


def test_untracked_buy_is_external_inflow():
    lg = make_ledger(False)
    lg.apply(Tx(1, 1, date(2024, 1, 2), "buy", D(500), asset_id=10, quantity=D(5)))
    assert lg.flows == [(date(2024, 1, 2), D(500))]
    assert (1, "EUR") not in lg.cash


def test_internal_transfer_has_no_flow():
    lg = make_ledger(True)
    lg.apply_all([
        Tx(1, 1, date(2024, 1, 1), "deposit", D(1000)),
        Tx(2, 1, date(2024, 1, 3), "transfer_out", D(300), link_id="t1"),
        Tx(3, 2, date(2024, 1, 3), "transfer_in", D(300), link_id="t1"),
    ])
    assert sum(f for _, f in lg.flows) == D(1000)
    assert lg.cash[(1, "EUR")] == D(700)
    assert lg.cash[(2, "EUR")] == D(300)


def test_foreign_asset_cost_in_base_uses_historical_fx():
    lg = make_ledger(True)
    lg.apply(Tx(1, 1, date(2024, 1, 2), "buy", D(100), asset_id=11, quantity=D(1), currency="USD"))
    assert lg.positions[11].cost == D(100)            # asset currency USD
    assert lg.positions[11].cost_base == D("90.0")    # EUR at 0.9


def test_sell_realised_and_split():
    lg = make_ledger(True)
    lg.apply_all([
        Tx(1, 1, date(2024, 1, 2), "buy", D(1000), asset_id=10, quantity=D(10)),
        Tx(2, 1, date(2024, 2, 1), "split", D(0), asset_id=10, quantity=D(2)),
        Tx(3, 1, date(2024, 3, 1), "sell", D(600), asset_id=10, quantity=D(10)),
    ])
    p = lg.positions[10]
    assert p.quantity == 10
    assert p.cost == D(500)
    assert p.realized_base == D(100)


def test_balance_adjustment_flow_is_delta():
    lg = make_ledger(True)
    lg.apply_all([
        Tx(1, 1, date(2024, 1, 1), "opening_balance", D(1000)),
        Tx(2, 1, date(2024, 2, 1), "balance_adjustment", D(1200)),
    ])
    assert lg.cash[(1, "EUR")] == D(1200)
    assert [f for _, f in lg.flows] == [D(1000), D(200)]


def test_xirr_simple_10pct():
    r = xirr([(date(2023, 1, 1), -1000), (date(2024, 1, 1), 1100)])
    assert r == pytest.approx(10.0, abs=0.01)


def test_twr_ignores_deposits():
    d0 = date(2024, 1, 1)
    values = [(d0, 100.0), (d0 + timedelta(days=1), 210.0)]
    idx = twr_index(values, {d0 + timedelta(days=1): 100.0})
    assert idx[-1][1] == pytest.approx(105.0)
    pr = period_returns(idx)
    assert pr["MAX"]["return_pct"] == pytest.approx(5.0)


def test_french_payment_and_schedule():
    pay = french_payment(100000, 3, 360)
    assert float(pay) == pytest.approx(421.60, abs=0.01)
    sched = amortization_schedule(100000, 3, 360, date(2024, 1, 1))
    assert len(sched) == 360
    assert float(sched[-1]["balance"]) == pytest.approx(0, abs=0.05)
    assert float(outstanding_at(sched, 100000, date(2024, 1, 15))) == 100000


def test_variable_rate_revision_changes_payment():
    sched = amortization_schedule(100000, 3, 120, date(2024, 1, 1), rate_changes=[(date(2025, 1, 15), 4)])
    assert sched[13]["payment"] > sched[0]["payment"]


def test_bill_yields():
    assert float(fi.bill_simple_yield(970, 1000, date(2024, 1, 1), date(2024, 12, 30))) == pytest.approx(3.0587, abs=1e-3)
    v = fi.bill_accreted_value(970, 1000, date(2024, 1, 1), date(2024, 12, 30), date(2024, 12, 30))
    assert v == 1000


def test_deposit_value_capped_at_maturity():
    v = fi.deposit_value(10000, 3, date(2024, 1, 1), date(2025, 1, 1), date(2026, 1, 1))
    assert float(v) == pytest.approx(10300.0, abs=0.5)


def test_bond_ytm_par_bond():
    y = fi.bond_ytm(100, 3, 1, date(2030, 6, 1), date(2025, 6, 1))
    assert y == pytest.approx(3.0, abs=0.02)


def test_planning_helpers():
    rows = compound_projection(0, 100, 0, 1)
    assert rows[-1]["value"] == pytest.approx(1200)
    f = fire_plan(24000, 600000, 0, 0, swr_pct=4, inflation_pct=0)
    assert f["fi_number"] == 600000 and f["reached"]
    mc = monte_carlo(10000, 100, 5, 5, 10, n_sims=200, goal=15000)
    assert len(mc["bands"]) == 6 and 0 <= mc["goal_probability"] <= 100
    rb = rebalance({"equity": 80, "fixed_income": 20}, {"equity": 60, "fixed_income": 40})
    assert rb["needs_rebalance"]
    assert {r["key"]: round(r["trade"]) for r in rb["rows"]} == {"equity": -20, "fixed_income": 20}
    assert emergency_fund(6000, 1000)["status"] == "ok"
    dd = max_drawdown([(date(2024, 1, 1), 100), (date(2024, 1, 2), 80), (date(2024, 1, 3), 120)])
    assert dd["max_drawdown_pct"] == pytest.approx(-20)

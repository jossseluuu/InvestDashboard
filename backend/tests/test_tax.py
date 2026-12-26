"""Golden tests for the Spanish tax engine (hand-computed expectations)."""

from datetime import date
from decimal import Decimal

import pytest

from domain.money import D
from tax.engine import TaxEvent, apply_scale, compensate, compute_lots, compute_year, rules_for, wealth_tax

_seq = iter(range(1, 10_000))


def ev(d, type_, key="ES0000000001", qty=None, amount=0, kind="stock", **kw):
    return TaxEvent(id=next(_seq), date=d, type=type_, key=key, kind=kind, name=key,
                    quantity=D(qty) if qty is not None else None, amount=D(amount), **kw)


def fx_usd(rate_by_date):
    return lambda ccy, d: D(rate_by_date[d]) if ccy == "USD" else D(1)


EUR = lambda c, d: D(1)  # noqa: E731


def test_fifo_across_accounts():
    events = [
        ev(date(2024, 1, 10), "buy", qty=10, amount=1000, account_name="A"),
        ev(date(2024, 2, 10), "buy", qty=10, amount=1200, account_name="B"),
        ev(date(2024, 3, 10), "sell", qty=15, amount=1950, account_name="B"),
    ]
    lr = compute_lots(events, EUR)
    d = lr.disposals[0]
    assert d.cost_eur == D(1600)
    assert d.gain_eur == D(350)
    assert lr.open_lots["ES0000000001"][0].qty == 5


def test_fx_gain_computed_at_each_date():
    d1, d2 = date(2024, 1, 10), date(2024, 6, 10)
    events = [ev(d1, "buy", key="US1", qty=10, amount=1000, currency="USD"),
              ev(d2, "sell", key="US1", qty=10, amount=1000, currency="USD")]
    lr = compute_lots(events, fx_usd({d1: "0.9", d2: "0.8"}))
    assert lr.disposals[0].gain_eur == D(-100)


def test_wash_sale_defers_and_releases():
    events = [
        ev(date(2024, 1, 2), "buy", qty=10, amount=1000),
        ev(date(2024, 3, 1), "sell", qty=10, amount=800),
        ev(date(2024, 3, 15), "buy", qty=10, amount=850),
        ev(date(2024, 12, 1), "sell", qty=10, amount=900),
    ]
    lr = compute_lots(events, EUR)
    first, second = lr.disposals
    assert first.gain_eur == D(-200) and first.deferred_loss == D(200) and first.computable_gain == 0
    assert second.gain_eur == D(50) and second.released_loss == D(200)
    assert second.computable_gain == D(-150)


def test_wash_sale_not_triggered_by_the_sold_lot_itself():
    events = [ev(date(2024, 1, 2), "buy", qty=10, amount=1000),
              ev(date(2024, 1, 20), "sell", qty=10, amount=900)]
    d = compute_lots(events, EUR).disposals[0]
    assert d.deferred_loss == 0 and d.computable_gain == D(-100)


def test_wash_sale_partial_and_unlisted_one_year():
    events = [
        ev(date(2023, 1, 2), "buy", key="FUND", kind="fund", qty=100, amount=1000, listed=False),
        ev(date(2024, 1, 2), "sell", key="FUND", kind="fund", qty=100, amount=800, listed=False),
        ev(date(2024, 9, 1), "buy", key="FUND", kind="fund", qty=50, amount=400, listed=False),
    ]
    d = compute_lots(events, EUR).disposals[0]
    assert d.deferred_loss == D(100)   # 50 % of the 200 loss


def test_crypto_not_subject_to_wash_sale_by_default():
    events = [ev(date(2024, 1, 2), "buy", key="BTC", kind="crypto", qty=1, amount=1000),
              ev(date(2024, 2, 1), "sell", key="BTC", kind="crypto", qty=1, amount=800),
              ev(date(2024, 2, 2), "buy", key="BTC", kind="crypto", qty=1, amount=810)]
    assert compute_lots(events, EUR).disposals[0].deferred_loss == 0


def test_fund_transfer_preserves_cost_and_date():
    events = [
        ev(date(2020, 5, 1), "buy", key="FUNDA", kind="fund", qty=100, amount=1000),
        ev(date(2023, 5, 1), "fund_transfer_out", key="FUNDA", kind="fund", qty=100, amount=1500,
           link_id="L1", transfer_eligible=True),
        ev(date(2023, 5, 1), "fund_transfer_in", key="FUNDB", kind="fund", qty=50, amount=1500,
           link_id="L1", transfer_eligible=True),
        ev(date(2024, 5, 1), "sell", key="FUNDB", kind="fund", qty=50, amount=1600),
    ]
    lr = compute_lots(events, EUR)
    assert len(lr.disposals) == 1
    d = lr.disposals[0]
    assert d.gain_eur == D(600)
    assert d.consumed[0][3] == date(2020, 5, 1)


def test_crypto_swap_is_taxable():
    events = [ev(date(2024, 1, 1), "buy", key="BTC", kind="crypto", qty=1, amount=1000),
              ev(date(2024, 6, 1), "swap_out", key="BTC", kind="crypto", qty=1, amount=1500, link_id="S"),
              ev(date(2024, 6, 1), "swap_in", key="ETH", kind="crypto", qty=10, amount=1500, link_id="S")]
    lr = compute_lots(events, EUR)
    assert lr.disposals[0].gain_eur == D(500)
    assert lr.open_lots["ETH"][0].cost_eur == D(1500)


def test_savings_scale_2024_and_2025():
    assert apply_scale(D(10000), rules_for(2024)["savings_brackets"]) == D(1980)
    # 2025: >300k at 30 %
    t = apply_scale(D(400000), rules_for(2025)["savings_brackets"])
    expected = D(6000) * D("0.19") + D(44000) * D("0.21") + D(150000) * D("0.23") + D(100000) * D("0.27") + D(100000) * D("0.30")
    assert t == expected


def test_compensation_cross_25pct_and_carryforward():
    r = rules_for(2024)
    c = compensate(2024, D(-1000), D(2000), [], r)
    assert c["rcm_after"] == D(1500) and c["gp_after"] == 0
    assert c["carryforwards_out"] == [{"origin_year": 2024, "kind": "gp", "amount": D(500)}]


def test_prior_carryforward_applied_and_expires():
    r = rules_for(2024)
    c = compensate(2024, D(1000), D(0), [{"origin_year": 2022, "kind": "gp", "amount": 300},
                                         {"origin_year": 2019, "kind": "gp", "amount": 999}], r)
    assert c["gp_after"] == D(700)
    c2 = compensate(2026, D(0), D(0), [{"origin_year": 2022, "kind": "gp", "amount": 300}], r)
    assert c2["carryforwards_out"] == []  # 2022 + 4 = 2026 last year → expires unused


def test_compute_year_with_dividend_double_taxation():
    events = [ev(date(2024, 3, 1), "dividend", key="US1", amount=100, tax_es=D("12.75"),
                 tax_foreign=D(15), source_country="US")]
    res = compute_year(2024, events, EUR)
    assert res["rcm"]["dividends"] == D(100)
    assert res["cuota_ahorro"] == D(19)
    assert res["double_taxation"]["deduction"] == D(15)
    assert res["result_estimate"] == D(19) - D(15) - D("12.75")


def test_letras_maturity_is_rcm():
    events = [ev(date(2024, 1, 10), "buy", key="LETRA", kind="bill", qty=1, amount=970),
              ev(date(2024, 12, 10), "maturity", key="LETRA", kind="bill", amount=1000)]
    res = compute_year(2024, events, EUR)
    assert res["rcm"]["transmission"] == D(30)
    assert res["gp"]["net"] == 0


def test_wealth_tax_basic():
    w = wealth_tax(2024, D(1500000), D(0), D(400000), D(0))
    assert w["habitual_home_exempt"] == D(300000)
    assert w["base_liquidable"] == D(500000)
    assert w["cuota_ip"] > 0 and w["must_file_714"]

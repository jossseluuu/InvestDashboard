"""Valuation service: replays the ledger and values every asset class at any date.

``Book`` loads a household's accounts/assets/transactions/valuations once and answers:
holdings(d), summary(d) and daily series(start, end) for snapshots, TWR and charts.
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from domain import fixed_income as fi
from domain.ledger import AccountInfo, AssetInfo, Ledger, sort_key
from domain.loans import amortization_schedule, outstanding_at
from domain.money import D, ONE, ZERO, HUNDRED, pct
from domain.returns import xirr
from models import Account, Asset, Household, Transaction, Valuation
from services import fx as fxs
from services import prices

NON_UNITISED = {"deposit", "real_estate", "p2p", "insurance", "vehicle", "collectible", "private_equity",
                "loan_given", "other", "mortgage", "loan", "credit_card_debt"}
LIQUIDITY_DEFAULT = {"cash": "immediate", "cash_equivalent": "days", "equity": "days", "fixed_income": "days",
                     "crypto": "days", "commodity": "days", "pension": "illiquid", "real_estate": "illiquid",
                     "insurance": "months", "alternative": "months", "liability": "immediate"}


@dataclass
class PriceInfo:
    price: Decimal | None
    currency: str
    source: str
    as_of: date | None
    stale: bool
    prev_close: Decimal | None = None


class Book:
    def __init__(self, session: Session, household_id: int, base: str | None = None,
                 user_id: int | None = None, account_ids: Iterable[int] | None = None):
        self.s = session
        self.household_id = household_id
        hh = session.get(Household, household_id)
        self.base = (base or (hh.base_currency if hh else "EUR")).upper()
        q = select(Account).where(Account.household_id == household_id)
        if account_ids:
            q = q.where(Account.id.in_(list(account_ids)))
        self.accounts: dict[int, Account] = {a.id: a for a in session.execute(q).scalars()}
        acc_ids = list(self.accounts) or [-1]
        self.assets: dict[int, Asset] = {a.id: a for a in session.execute(
            select(Asset).where(Asset.household_id == household_id, Asset.account_id.in_(acc_ids))).scalars()}
        self.txs: list[Transaction] = sorted(session.execute(
            select(Transaction).where(Transaction.household_id == household_id,
                                      Transaction.account_id.in_(acc_ids))).unique().scalars(), key=sort_key)
        self._assets_with_txs: set[int] = {t.asset_id for t in self.txs if t.asset_id}
        vals = session.execute(select(Valuation).where(Valuation.asset_id.in_(list(self.assets) or [-1]))
                               .order_by(Valuation.date)).scalars().all()
        self.valuations: dict[tuple[int, bool], tuple[list[date], list[Decimal]]] = {}
        for v in vals:
            ds, vs = self.valuations.setdefault((v.asset_id, bool(v.is_unit_price)), ([], []))
            ds.append(v.date)
            vs.append(v.value)
        self.loan_ledger_assets = {t.asset_id for t in self.txs
                                   if t.asset_id and t.type in ("loan_disbursement", "loan_payment", "opening_balance")
                                   and self.assets.get(t.asset_id) is not None
                                   and self.assets[t.asset_id].valuation_method == "loan"}
        self.user_id = user_id
        self.share: dict[int, Decimal] = {}
        for acc in self.accounts.values():
            if user_id is None:
                self.share[acc.id] = ONE
            else:
                owners = {o.user_id: o.share for o in acc.owners}
                self.share[acc.id] = owners.get(user_id, ZERO) if owners else ONE
        self._schedules: dict[int, list[dict] | None] = {}

    # ── helpers ───────────────────────────────────────────────────────────────
    def fx(self, ccy: str, on: date) -> Decimal:
        return fxs.eur_per(ccy, on)

    def to_base(self, amount: Decimal, ccy: str, on: date) -> Decimal:
        if amount == ZERO or ccy == self.base:
            return amount
        return fxs.convert(amount, ccy, self.base, on)

    def new_ledger(self) -> Ledger:
        accs = [AccountInfo(a.id, a.currency, a.track_cash, bool((a.params or {}).get("multi_currency")))
                for a in self.accounts.values()]
        assets = [AssetInfo(a.id, a.account_id, a.currency, a.kind, a.asset_class, a.kind not in NON_UNITISED)
                  for a in self.assets.values()]
        return Ledger(accs, assets, self.fx, self.base)

    def ledger_at(self, on: date) -> Ledger:
        lg = self.new_ledger()
        for tx in self.txs:
            if tx.date > on:
                break
            lg.apply(tx)
        return lg

    def _valuation_at(self, asset_id: int, on: date, unit: bool) -> tuple[Decimal, date] | None:
        series = self.valuations.get((asset_id, unit))
        if not series:
            return None
        ds, vs = series
        i = bisect.bisect_right(ds, on) - 1
        return (vs[i], ds[i]) if i >= 0 else None

    def market_price(self, asset: Asset, on: date, live: bool) -> PriceInfo | None:
        per_gram = asset.price_source == "metal" and (asset.params or {}).get("unit", "oz") == "g"
        if asset.symbol and asset.price_source in ("yfinance", "ft", "coingecko", "metal"):
            if live:
                q = prices.get_quote(asset.symbol, asset.price_source)
                if q and q.get("price") is not None:
                    p = D(q["price"])
                    prev = D(q["prev_close"]) if q.get("prev_close") is not None else None
                    if per_gram:
                        p, prev = p / prices.TROY_OUNCE_G, (prev / prices.TROY_OUNCE_G if prev else None)
                    return PriceInfo(p, q["currency"], q["source"], on, bool(q.get("stale")), prev)
            h = prices.price_on(asset.symbol, on)
            if h:
                p, ccy, d = h
                if per_gram:
                    p = p / prices.TROY_OUNCE_G
                return PriceInfo(p, ccy or asset.currency, "history", d, (on - d).days > 5)
        unit = self._valuation_at(asset.id, on, True)
        if unit:
            return PriceInfo(unit[0], asset.currency, "manual", unit[1], (on - unit[1]).days > 45)
        return None

    def loan_schedule(self, asset: Asset) -> list[dict] | None:
        if asset.id in self._schedules:
            return self._schedules[asset.id]
        p = asset.params or {}
        try:
            sched = amortization_schedule(
                D(p["principal"]), D(p.get("annual_rate", 0)), int(p["term_months"]),
                date.fromisoformat(p["start_date"]),
                rate_changes=[(date.fromisoformat(r["date"]), float(r["rate"])) for r in p.get("rate_changes", [])],
                prepayments=[(date.fromisoformat(x["date"]), float(x["amount"]), x.get("mode", "reduce_term"))
                             for x in p.get("prepayments", [])])
        except (KeyError, ValueError, TypeError):
            sched = None
        self._schedules[asset.id] = sched
        return sched

    # ── valuation of one asset ────────────────────────────────────────────────
    def value_asset(self, asset: Asset, lg: Ledger, on: date, live: bool = False) -> dict:
        pos = lg.positions.get(asset.id)
        qty = pos.quantity if pos else ZERO
        cost = pos.cost if pos else ZERO
        p = asset.params or {}
        info: PriceInfo | None = None
        value: Decimal = ZERO
        method = asset.valuation_method
        status = "ok"

        def total_or_cost() -> tuple[Decimal, str, PriceInfo | None]:
            total = self._valuation_at(asset.id, on, False)
            if total:
                return total[0], "manual", PriceInfo(None, asset.currency, "manual", total[1],
                                                     (on - total[1]).days > 45)
            return cost, "cost", None

        if method == "market":
            if pos is None or (pos.closed and qty == ZERO):
                value = ZERO
            elif qty > ZERO:
                info = self.market_price(asset, on, live)
                if info and info.price is not None:
                    px = info.price if info.currency == asset.currency else \
                        fxs.convert(info.price, info.currency, asset.currency, on)
                    value = qty * px
                    if info.stale:
                        status = "stale"
                else:
                    value, status, info = total_or_cost()
            else:  # contributions without units (p.ej. plan de pensiones por importe)
                value, status, info = total_or_cost()
        elif method == "fixed_income":
            if pos is None or pos.closed or (cost == ZERO and qty == ZERO):
                value = ZERO
            elif asset.kind == "deposit":
                start = date.fromisoformat(p["start_date"]) if p.get("start_date") else (pos.first_date or on)
                mat = date.fromisoformat(p["maturity_date"]) if p.get("maturity_date") else None
                if p.get("payout", "maturity") == "periodic":
                    value = cost
                else:
                    value = fi.deposit_value(cost, p.get("tae", 0), start, mat, on, p.get("compounding", "annual"))
                status = "model"
            elif asset.kind == "bill":
                info = self.market_price(asset, on, live) if asset.symbol else None
                face_unit = D(p.get("face_value", 1000))
                if info and info.price:
                    value = qty * info.price
                elif p.get("maturity_date"):
                    mat = date.fromisoformat(p["maturity_date"])
                    value = fi.bill_accreted_value(cost, face_unit * (qty or ONE), pos.first_date or on, mat, on)
                    status = "model"
                else:
                    value, status = cost, "cost"
            else:  # bond
                info = self.market_price(asset, on, live) if asset.symbol else None
                face = D(p.get("face_value", 1000)) * (qty or ONE)
                if info and info.price:
                    value = face * info.price / HUNDRED if p.get("quote_pct", True) else qty * info.price
                elif p.get("maturity_date"):
                    mat = date.fromisoformat(p["maturity_date"])
                    cost_pct = cost / face * HUNDRED if face else HUNDRED
                    clean = fi.bond_amortised_clean(cost_pct, pos.first_date or on, mat, on)
                    accrued = fi.accrued_interest(face, p.get("coupon_rate", 0), int(p.get("frequency", 1)), mat, on)
                    value = face * clean / HUNDRED + accrued
                    status = "model"
                else:
                    value, status = cost, "cost"
        elif method == "loan":
            if asset.id in self.loan_ledger_assets:
                value = cost
            else:
                sched = self.loan_schedule(asset)
                if sched:
                    start = date.fromisoformat(p["start_date"])
                    value = outstanding_at(sched, D(p["principal"]), on) if on >= start else ZERO
                    status = "schedule"
                else:
                    total = self._valuation_at(asset.id, on, False)
                    value = total[0] if total else ZERO
            value = -abs(value)
        else:  # manual valuation
            total = self._valuation_at(asset.id, on, False)
            if total:
                value, vdate = total
                dep = D(p.get("depreciation_pct", 0))
                if dep and on > vdate:
                    years = (on - vdate).days / 365.0
                    value = value * D(float(ONE - dep / HUNDRED) ** years)
                info = PriceInfo(None, asset.currency, "manual", vdate, (on - vdate).days > 400)
                if info.stale:
                    status = "stale"
                if pos is not None and pos.closed and pos.cost == ZERO and vdate < (pos.first_date or vdate):
                    value = ZERO
            elif pos is not None:
                value, status = (ZERO if pos.closed else cost), "cost"
            if asset.is_liability:
                value = -abs(value)

        value_base = self.to_base(value, asset.currency, on)
        return {"value": value, "value_base": value_base, "quantity": qty, "cost": cost,
                "cost_base": pos.cost_base if pos else ZERO, "price": info.price if info else None,
                "price_currency": info.currency if info else asset.currency,
                "prev_close": info.prev_close if info else None, "price_source": info.source if info else None,
                "as_of": info.as_of if info else None, "status": status}

    def _include(self, asset: Asset, pos) -> bool:
        if pos is not None:
            return True
        return asset.valuation_method in ("manual", "loan") and (
            (asset.id, False) in self.valuations or asset.valuation_method == "loan")

    # ── aggregate views ───────────────────────────────────────────────────────
    def holdings(self, on: date | None = None, live: bool | None = None) -> dict:
        on = on or date.today()
        live = (on >= date.today()) if live is None else live
        lg = self.ledger_at(on)
        rows = []
        for asset in self.assets.values():
            pos = lg.positions.get(asset.id)
            share = self.share.get(asset.account_id, ONE)
            if share == ZERO or not self._include(asset, pos):
                continue
            v = self.value_asset(asset, lg, on, live)
            closed = bool(pos and pos.closed and v["value"] == ZERO)
            if v["value"] == ZERO and pos is None:
                continue
            vb = v["value_base"] * share
            cost_b = v["cost_base"] * share
            realized = (pos.realized_base if pos else ZERO) * share
            income = (pos.income_base if pos else ZERO) * share
            day_change = ZERO
            if v["prev_close"] is not None and v["price"] is not None and v["quantity"]:
                day_change = self.to_base(v["quantity"] * (v["price"] - v["prev_close"]),
                                          v["price_currency"], on) * share
            # assets known only through valuations (no purchase recorded) have no cost basis: no gain to show
            unreal = (vb - cost_b) if (pos is not None and not asset.is_liability and not closed) else ZERO
            flows = [(d, float(a * share)) for d, a in (pos.flows_base if pos else [])]
            asset_xirr = xirr(flows + ([(on, float(vb))] if vb else [])) if flows and not asset.is_liability else None
            acc = self.accounts[asset.account_id]
            p = asset.params or {}
            rows.append({
                "asset_id": asset.id, "account_id": asset.account_id, "account_name": acc.name,
                "institution": acc.institution, "name": asset.name, "kind": asset.kind,
                "asset_class": asset.asset_class, "symbol": asset.symbol, "isin": asset.isin,
                "currency": asset.currency, "quantity": v["quantity"] * share, "price": v["price"],
                "price_currency": v["price_currency"], "price_source": v["price_source"], "as_of": v["as_of"],
                "status": v["status"], "value": v["value"] * share, "value_base": vb, "cost_base": cost_b,
                "unrealized_base": unreal, "unrealized_pct": pct(unreal, cost_b) if cost_b else None,
                "cost_known": pos is not None,
                "realized_base": realized, "income_base": income,
                "total_return_base": unreal + realized + income, "xirr_pct": asset_xirr,
                "day_change_base": day_change, "country": asset.country, "sector": asset.sector,
                "region": asset.region, "risk_level": asset.risk_level,
                "liquidity": asset.liquidity or LIQUIDITY_DEFAULT.get(asset.asset_class, "days"),
                "ter": asset.ter, "maturity_date": p.get("maturity_date"), "is_liability": asset.is_liability,
                "needs_review": asset.needs_review, "closed": closed, "account_country": acc.country,
                "share": share,
            })
        cash_rows = []
        for acc in self.accounts.values():
            share = self.share.get(acc.id, ONE)
            if not acc.track_cash or share == ZERO:
                continue
            for ccy, bal in lg.cash_balance(acc.id).items():
                cash_rows.append({"account_id": acc.id, "account_name": acc.name, "institution": acc.institution,
                                  "account_type": acc.type, "currency": ccy, "balance": bal * share,
                                  "value_base": self.to_base(bal, ccy, on) * share,
                                  "tae": (acc.params or {}).get("tae"), "account_country": acc.country})
        return {"date": on, "base": self.base, "assets": rows, "cash": cash_rows, "ledger": lg}

    def summary(self, on: date | None = None, live: bool | None = None) -> dict:
        h = self.holdings(on, live)
        rows, cash = h["assets"], h["cash"]
        assets_total = sum((r["value_base"] for r in rows if not r["is_liability"]), ZERO) + \
            sum((c["value_base"] for c in cash if c["value_base"] > ZERO), ZERO)
        liabilities = -sum((r["value_base"] for r in rows if r["is_liability"]), ZERO) - \
            sum((c["value_base"] for c in cash if c["value_base"] < ZERO), ZERO)
        net = assets_total - liabilities
        dims = ("asset_class", "account", "currency", "country", "sector", "liquidity", "risk", "institution")
        bd: dict[str, dict[str, Decimal]] = {k: defaultdict(lambda: ZERO) for k in dims}
        for r in rows:
            if r["is_liability"] or r["value_base"] <= ZERO:
                continue
            v = r["value_base"]
            bd["asset_class"][r["asset_class"]] += v
            bd["account"][r["account_name"]] += v
            bd["currency"][r["currency"]] += v
            bd["country"][r["country"] or "??"] += v
            if r["asset_class"] == "equity":
                bd["sector"][r["sector"] or "Sin clasificar"] += v
            bd["liquidity"][r["liquidity"]] += v
            bd["risk"][str(r["risk_level"] or "?")] += v
            bd["institution"][r["institution"] or r["account_name"]] += v
        for c in cash:
            v = c["value_base"]
            if v <= ZERO:
                continue
            bd["asset_class"]["cash"] += v
            bd["account"][c["account_name"]] += v
            bd["currency"][c["currency"]] += v
            bd["country"][c["account_country"] or "ES"] += v
            bd["liquidity"]["immediate"] += v
            bd["risk"]["1"] += v
            bd["institution"][c["institution"] or c["account_name"]] += v
        invested = sum((r["cost_base"] for r in rows if not r["is_liability"] and not r["closed"]), ZERO)
        unreal = sum((r["unrealized_base"] for r in rows), ZERO)
        day = sum((r["day_change_base"] for r in rows), ZERO)
        stale = [r["name"] for r in rows if r["status"] in ("stale", "cost") and r["value_base"] and not r["closed"]]
        lg: Ledger = h["ledger"]
        return {
            "date": h["date"], "base": self.base, "assets_total": assets_total, "liabilities_total": liabilities,
            "net_worth": net, "invested": invested, "unrealized": unreal, "day_change": day,
            "day_change_pct": pct(day, net - day) if (net - day) else ZERO,
            "cash_total": sum((c["value_base"] for c in cash), ZERO),
            "realized_total": sum((r["realized_base"] for r in rows), ZERO),
            "income_total": sum((r["income_base"] for r in rows), ZERO),
            "breakdowns": {k: dict(v) for k, v in bd.items()},
            "net_contributions": sum((a for _, a in lg.flows), ZERO),
            "stale_assets": stale, "holdings": rows, "cash": cash,
        }

    # ── daily series (snapshots / TWR) ────────────────────────────────────────
    def series(self, start: date, end: date | None = None) -> list[dict]:
        """Daily totals from start to end (inclusive), replaying the ledger incrementally."""
        end = end or date.today()
        lg = self.new_ledger()
        i, n = 0, len(self.txs)
        out = []
        while i < n and self.txs[i].date < start:
            lg.apply(self.txs[i])
            i += 1
        # Assets with no ledger history (valuation-only items, schedule-based loans) enter and leave the
        # balance sheet without a transaction. Their appearance is an external flow, not performance.
        ledgerless = {a.id for a in self.assets.values() if a.id not in self._assets_with_txs}
        prev_vb: dict[int, Decimal] = {}
        for aid in ledgerless:
            asset = self.assets[aid]
            if self._include(asset, None):
                prev_vb[aid] = self.value_asset(asset, lg, start - timedelta(days=1), live=False)["value_base"] \
                    * self.share.get(asset.account_id, ONE)
        d = start
        while d <= end:
            day_flow = ZERO
            while i < n and self.txs[i].date <= d:
                tx = self.txs[i]
                day_flow += lg.apply(tx) * self.share.get(tx.account_id, ONE)
                i += 1
            assets_v, liab_v, invested = ZERO, ZERO, ZERO
            by_class: dict[str, Decimal] = defaultdict(lambda: ZERO)
            stale = False
            for asset in self.assets.values():
                pos = lg.positions.get(asset.id)
                share = self.share.get(asset.account_id, ONE)
                if share == ZERO or not self._include(asset, pos):
                    continue
                v = self.value_asset(asset, lg, d, live=False)
                vb = v["value_base"] * share
                if asset.id in ledgerless:
                    before = prev_vb.get(asset.id, ZERO)
                    if before == ZERO and vb != ZERO:
                        day_flow += vb          # first appearance: brought in from outside
                    elif before != ZERO and vb == ZERO:
                        day_flow += -before     # disappeared (sold/settled outside the ledger)
                    prev_vb[asset.id] = vb
                if v["status"] in ("stale", "cost") and vb and v["quantity"]:
                    stale = True
                if asset.is_liability:
                    liab_v += -vb
                else:
                    assets_v += vb
                    if not (pos and pos.closed):
                        invested += v["cost_base"] * share
                    by_class[asset.asset_class] += vb
            for (acc_id, ccy), bal in lg.cash.items():
                vb = self.to_base(bal, ccy, d) * self.share.get(acc_id, ONE)
                if vb >= ZERO:
                    assets_v += vb
                    by_class["cash"] += vb
                else:
                    liab_v += -vb
            out.append({"date": d, "assets_total": assets_v, "liabilities_total": liab_v,
                        "net_worth": assets_v - liab_v, "invested_total": invested, "external_flow": day_flow,
                        "by_class": dict(by_class), "stale": stale})
            d += timedelta(days=1)
        return out

    def first_date(self) -> date | None:
        return self.txs[0].date if self.txs else None

    def market_symbols(self) -> list[tuple[str, str]]:
        return sorted({(a.symbol, a.price_source) for a in self.assets.values()
                       if a.symbol and a.price_source in ("yfinance", "metal", "ft", "coingecko") and not a.archived})


def jsonable(obj):
    """Recursively convert Decimal/date for JSON responses."""
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items() if k != "ledger"}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if hasattr(obj, "__dataclass_fields__"):
        return jsonable({k: getattr(obj, k) for k in obj.__dataclass_fields__})
    return obj

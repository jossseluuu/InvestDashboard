"""Ledger replay engine (pure): turns ordered transactions into positions, cash balances and
external cash flows.

Conventions
-----------
* ``tx.amount`` is the gross amount (positive) in ``tx.currency``.
* Cash is tracked per (account_id, currency) only for accounts with ``track_cash``.
* External flows (money crossing the boundary of the tracked wealth) are what TWR/XIRR use.
  Internal transfers, swaps and fund transfers never create external flows.
* Positions keep an average-cost basis (for display/unrealised P&L). Tax lots (FIFO) live in
  ``domain.lots`` and are computed separately.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Callable, Iterable

from domain.money import D, ZERO

FxFn = Callable[[str, date], Decimal]  # EUR per 1 unit of currency at date

# Processing order inside a day: outgoing legs before incoming legs, splits first.
_ORDER = {
    "split": 0, "opening_balance": 1,
    "transfer_out": 2, "fund_transfer_out": 2, "swap_out": 2, "sell": 3, "maturity": 3, "benefit": 3,
    "transfer_in": 4, "fund_transfer_in": 4, "swap_in": 4,
}

INCOME_TYPES = {"dividend", "interest", "coupon", "rent"}
UNIT_IN = {"buy", "transfer_in", "fund_transfer_in", "swap_in", "staking_reward", "airdrop", "contribution"}


def sort_key(tx: Any) -> tuple:
    return (tx.date, _ORDER.get(tx.type, 5), tx.id or 0)


@dataclass
class AccountInfo:
    id: int
    currency: str
    track_cash: bool = True
    multi_currency: bool = False   # True: keeps separate cash per currency (IBKR, Revolut…); False: auto-FX


@dataclass
class AssetInfo:
    id: int
    account_id: int
    currency: str
    kind: str
    asset_class: str
    unitised: bool = True   # False for deposits, p2p, real estate, loans… valued by principal


@dataclass
class Position:
    asset_id: int
    quantity: Decimal = ZERO
    cost: Decimal = ZERO          # average-cost basis in asset currency (principal for non-unitised)
    cost_base: Decimal = ZERO     # same basis in base currency at historical FX
    realized_base: Decimal = ZERO
    income_base: Decimal = ZERO   # gross income received (dividends, interest, coupons, rent)
    fees_base: Decimal = ZERO
    taxes_base: Decimal = ZERO
    first_date: date | None = None
    closed: bool = False
    flows_base: list[tuple[date, Decimal]] = field(default_factory=list)  # investor view: -in, +out

    def reduce(self, qty: Decimal | None) -> tuple[Decimal, Decimal]:
        """Remove `qty` units (or everything if None/≥ holding). Returns (cost, cost_base) removed."""
        if self.quantity <= ZERO or qty is None or qty >= self.quantity:
            c, cb = self.cost, self.cost_base
            self.quantity, self.cost, self.cost_base = ZERO, ZERO, ZERO
            return c, cb
        return self.reduce_fraction(qty / self.quantity)

    def reduce_fraction(self, frac: Decimal) -> tuple[Decimal, Decimal]:
        frac = max(ZERO, min(frac, Decimal(1)))
        c, cb = self.cost * frac, self.cost_base * frac
        self.quantity -= self.quantity * frac
        self.cost -= c
        self.cost_base -= cb
        return c, cb


class Ledger:
    def __init__(self, accounts: Iterable[AccountInfo], assets: Iterable[AssetInfo], fx: FxFn,
                 base_currency: str = "EUR") -> None:
        self.accounts = {a.id: a for a in accounts}
        self.assets = {a.id: a for a in assets}
        self.fx = fx
        self.base = base_currency
        self.positions: dict[int, Position] = {}
        self.cash: dict[tuple[int, str], Decimal] = {}
        self._pending_transfer: dict[str, tuple[Decimal, Decimal]] = {}  # link_id -> (cost_base, qty)
        self.flows: list[tuple[date, Decimal]] = []   # external flows in base currency (+ = money in)
        self.income: list[tuple[date, str, int | None, Decimal]] = []  # (date, type, asset_id, gross base)

    # ── conversion helpers ────────────────────────────────────────────────────
    def to_base(self, amount: Decimal, currency: str, on: date, explicit_rate: Decimal | None = None) -> Decimal:
        if amount == ZERO:
            return ZERO
        eur = amount * explicit_rate if explicit_rate else (
            amount if currency == "EUR" else amount * self.fx(currency, on))
        if self.base == "EUR":
            return eur
        return eur / self.fx(self.base, on)

    def convert(self, amount: Decimal, frm: str, to: str, on: date) -> Decimal:
        if frm == to or amount == ZERO:
            return amount
        eur = amount if frm == "EUR" else amount * self.fx(frm, on)
        return eur if to == "EUR" else eur / self.fx(to, on)

    def _pos(self, asset_id: int) -> Position:
        if asset_id not in self.positions:
            self.positions[asset_id] = Position(asset_id)
        return self.positions[asset_id]

    def _cash(self, account_id: int, currency: str, delta: Decimal) -> None:
        acc = self.accounts.get(account_id)
        if acc is None or not acc.track_cash or delta == ZERO:
            return
        k = (account_id, currency)
        self.cash[k] = self.cash.get(k, ZERO) + delta

    def cash_balance(self, account_id: int) -> dict[str, Decimal]:
        return {c: v for (a, c), v in self.cash.items() if a == account_id}

    # ── replay ────────────────────────────────────────────────────────────────
    def apply_all(self, txs: Iterable[Any]) -> "Ledger":
        for tx in sorted(txs, key=sort_key):
            self.apply(tx)
        return self

    def apply(self, tx: Any) -> Decimal:
        """Apply one transaction. Returns the external flow it generated (base currency)."""
        t = tx.type
        acc = self.accounts.get(tx.account_id)
        tracked = bool(acc and acc.track_cash)
        ccy = tx.currency
        amount, fee = D(tx.amount), D(getattr(tx, "fee", 0))
        tax_es, tax_fx = D(getattr(tx, "tax_withheld", 0)), D(getattr(tx, "tax_withheld_foreign", 0))
        qty = D(tx.quantity) if tx.quantity is not None else None
        rate = D(tx.fx_rate) if getattr(tx, "fx_rate", None) else None
        b = lambda x: self.to_base(x, ccy, tx.date, rate)  # noqa: E731
        asset = self.assets.get(tx.asset_id) if tx.asset_id else None
        pos = self._pos(tx.asset_id) if tx.asset_id else None
        if pos and pos.first_date is None and t not in ("split",):
            pos.first_date = tx.date
        in_asset_ccy = (lambda x: self.convert(x, ccy, asset.currency, tx.date)) if asset else (lambda x: x)
        flow = ZERO
        if acc is not None and not acc.multi_currency and ccy != acc.currency and t != "balance_adjustment":
            # single-currency account: the broker/bank converts automatically, so cash moves in the account's
            # currency at the transaction's own rate (fx_rate = EUR per unit) when given, else at the ECB rate
            acc_ccy = acc.currency

            def settle(account_id: int, _ccy: str, delta: Decimal) -> None:
                if rate and acc_ccy == "EUR":
                    conv = delta * rate
                else:
                    conv = self.convert(delta, ccy, acc_ccy, tx.date)
                self._cash(account_id, acc_ccy, conv)
        else:
            settle = self._cash

        if t == "opening_balance":
            if pos is not None:
                pos.quantity += qty or ZERO
                pos.cost += in_asset_ccy(amount)
                pos.cost_base += b(amount)
                pos.flows_base.append((tx.date, -b(amount)))
            else:
                settle(tx.account_id, ccy, amount)
            flow = b(amount)

        elif t in ("deposit", "income"):
            settle(tx.account_id, ccy, amount - fee)
            flow = b(amount - fee) if tracked else ZERO
        elif t in ("withdrawal", "expense"):
            settle(tx.account_id, ccy, -(amount + fee))
            flow = -b(amount + fee) if tracked else ZERO
        elif t == "transfer_out":
            settle(tx.account_id, ccy, -(amount + fee))
            if fee and tracked:
                pass  # fee is a cost, not a flow
        elif t == "transfer_in":
            settle(tx.account_id, ccy, amount)
        elif t == "balance_adjustment":
            if tracked:
                cur = self.cash.get((tx.account_id, ccy), ZERO)
                delta = amount - cur
                self.cash[(tx.account_id, ccy)] = amount
                flow = b(delta)

        elif t in ("buy", "contribution", "loan_disbursement"):
            gross = amount + (fee if t == "buy" else ZERO)
            if pos is not None:
                if t == "loan_disbursement":
                    pos.cost += in_asset_ccy(amount)       # outstanding principal
                    pos.cost_base += b(amount)
                else:
                    pos.quantity += qty or ZERO
                    pos.cost += in_asset_ccy(gross)
                    pos.cost_base += b(gross)
                    pos.fees_base += b(fee)
                    pos.flows_base.append((tx.date, -b(gross)))
                    pos.closed = False
            if t == "loan_disbursement":
                settle(tx.account_id, ccy, amount)
                flow = ZERO if tracked else -b(amount)
            else:
                settle(tx.account_id, ccy, -gross)
                flow = ZERO if tracked else b(gross)

        elif t in ("sell", "maturity", "benefit"):
            net = amount - fee - tax_es
            if pos is not None:
                if asset is not None and not asset.unitised and t != "maturity" and pos.cost > ZERO:
                    # principal-based asset (P2P, inmueble…): partial sale/repayment by amount
                    removed_c, removed_cb = pos.reduce_fraction(in_asset_ccy(amount) / pos.cost)
                else:
                    removed_c, removed_cb = pos.reduce(qty if t != "maturity" else None)
                pos.realized_base += b(amount - fee) - removed_cb
                pos.fees_base += b(fee)
                pos.taxes_base += b(tax_es)
                pos.flows_base.append((tx.date, b(net)))
                if pos.quantity <= ZERO:
                    pos.closed = True
            settle(tx.account_id, ccy, net)
            flow = ZERO if tracked else -b(net)

        elif t in INCOME_TYPES:
            net = amount - fee - tax_es - tax_fx
            self.income.append((tx.date, t, tx.asset_id, b(amount)))
            if pos is not None:
                pos.income_base += b(amount)
                pos.taxes_base += b(tax_es + tax_fx)
                pos.fees_base += b(fee)
                pos.flows_base.append((tx.date, b(net)))
            settle(tx.account_id, ccy, net)
            flow = ZERO if tracked else -b(net)

        elif t in ("staking_reward", "airdrop"):
            if pos is not None:
                pos.quantity += qty or ZERO
                pos.cost += in_asset_ccy(amount)   # valor de mercado = coste fiscal
                pos.cost_base += b(amount)
                pos.income_base += b(amount)
            self.income.append((tx.date, t, tx.asset_id, b(amount)))

        elif t == "fee":
            if pos is not None:
                pos.fees_base += b(amount)
            settle(tx.account_id, ccy, -amount)
        elif t == "tax":
            if pos is not None:
                pos.taxes_base += b(amount)
            settle(tx.account_id, ccy, -amount)
            if pos is None and tracked:
                flow = -b(amount)   # impuesto personal (IRPF) = salida del patrimonio
        elif t == "tax_refund":
            settle(tx.account_id, ccy, amount)
            if pos is None and tracked:
                flow = b(amount)

        elif t == "split":
            if pos is not None and qty and qty > ZERO:
                pos.quantity *= qty

        elif t in ("swap_out", "fund_transfer_out"):
            if pos is not None:
                _, cb = pos.reduce(qty)
                if t == "swap_out":
                    pos.realized_base += b(amount) - cb
                    pos.flows_base.append((tx.date, b(amount)))
                else:
                    self._pending_transfer[tx.link_id or f"tx{tx.id}"] = (cb, qty or ZERO)
                    pos.flows_base.append((tx.date, cb))
                if pos.quantity <= ZERO:
                    pos.closed = True
        elif t in ("swap_in", "fund_transfer_in"):
            if pos is not None:
                pos.quantity += qty or ZERO
                if t == "fund_transfer_in" and tx.link_id in self._pending_transfer:
                    cb, _ = self._pending_transfer.pop(tx.link_id)
                    pos.cost_base += cb
                    pos.cost += self.convert(cb, self.base, asset.currency, tx.date) if asset else cb
                    pos.flows_base.append((tx.date, -cb))
                else:
                    pos.cost += in_asset_ccy(amount)
                    pos.cost_base += b(amount)
                    pos.flows_base.append((tx.date, -b(amount)))
                pos.closed = False

        elif t == "loan_payment":
            # amount = principal amortised, fee = interest paid
            if pos is not None:
                principal_c = in_asset_ccy(amount)
                ratio = (principal_c / pos.cost) if pos.cost else ZERO
                pos.cost_base -= pos.cost_base * min(ratio, D(1))
                pos.cost = max(ZERO, pos.cost - principal_c)
                pos.fees_base += b(fee)
            settle(tx.account_id, ccy, -(amount + fee))
            flow = ZERO if tracked else b(amount)

        elif t == "write_off":
            if pos is not None:
                c, cb = (pos.reduce(qty) if (asset and asset.unitised and qty) else (None, None))
                if c is None:
                    loss_c = min(in_asset_ccy(amount), pos.cost)
                    frac = loss_c / pos.cost if pos.cost else ZERO
                    cb = pos.cost_base * frac
                    pos.cost -= loss_c
                    pos.cost_base -= cb
                pos.realized_base -= cb

        if flow:
            self.flows.append((tx.date, flow))
        return flow

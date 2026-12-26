"""Spanish personal income tax engine (territorio común) — ESTIMATION ONLY.

Pure functions over per-taxpayer events (already scaled by ownership share):

* FIFO lots per homogeneous security (ISIN/symbol) ACROSS ALL ACCOUNTS (art. 37.2 LIRPF).
* Gains computed in EUR with FX at acquisition and transmission dates.
* Fund transfers between eligible IIC carry original cost and dates (art. 94 LIRPF).
* Crypto swaps are taxable disposals.
* Loss-repurchase rule (art. 33.5.f/g): window 2 months (listed) / 1 year (unlisted); deferred loss is
  released when the replacement units are disposed of.
* Savings-base offsetting (art. 49): cross 25 % limit, 4-year carryforwards.
* Double taxation deduction (art. 80) capped at treaty rate and Spanish average rate.

Parameters live in tax/rules/es.json per year (with sources). Nothing here is tax advice.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Callable

from dateutil.relativedelta import relativedelta

from domain.money import D, ZERO, HUNDRED, ONE

RULES_PATH = Path(__file__).parent / "rules" / "es.json"
FxFn = Callable[[str, date], Decimal]


# ── Rules ─────────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _raw_rules() -> dict:
    return json.loads(RULES_PATH.read_text(encoding="utf-8"))


def available_years() -> list[int]:
    return sorted(int(y) for y in _raw_rules()["years"])


def rules_for(year: int) -> dict:
    raw = _raw_rules()
    years = raw["years"]
    y = str(year)
    if y not in years:
        known = [int(k) for k in years]
        older = [k for k in known if k <= year]
        y = str(max(older) if older else min(known))
    chain, cur = [], y
    while cur:
        chain.append(years[cur])
        cur = years[cur].get("inherits")
    merged: dict = dict(raw["defaults"])
    for part in reversed(chain):
        merged.update({k: v for k, v in part.items() if k != "inherits"})
    merged["year"] = year
    merged["rules_year"] = int(y)
    merged["casillas"] = raw.get("renta_casillas", {})
    return merged


def apply_scale(base: Decimal, scale: list) -> Decimal:
    """Progressive scale [[upper, pct], …] (upper None = ∞)."""
    tax, lower, b = ZERO, ZERO, D(base)
    if b <= ZERO:
        return ZERO
    for upper, rate in scale:
        top = D(upper) if upper is not None else b
        if b > lower:
            tax += (min(b, top) - lower) * D(rate) / HUNDRED
        lower = top
        if upper is None or b <= top:
            break
    return tax


# ── Events ────────────────────────────────────────────────────────────────────

@dataclass
class TaxEvent:
    id: int
    date: date
    type: str
    key: str                     # homogeneous security key (ISIN/symbol)
    kind: str                    # asset kind
    name: str
    quantity: Decimal | None
    amount: Decimal              # gross, tx currency
    fee: Decimal = ZERO
    tax_es: Decimal = ZERO
    tax_foreign: Decimal = ZERO
    currency: str = "EUR"
    fx_rate: Decimal | None = None
    source_country: str | None = None
    link_id: str | None = None
    listed: bool = True
    transfer_eligible: bool = False
    account_country: str = "ES"
    account_name: str = ""
    needs_review: bool = False
    asset_id: int | None = None
    params: dict = field(default_factory=dict)


def to_eur(ev: TaxEvent, amount: Decimal, fx: FxFn) -> Decimal:
    if amount == ZERO or ev.currency == "EUR":
        return amount
    if ev.fx_rate:
        return amount * ev.fx_rate
    return amount * fx(ev.currency, ev.date)


@dataclass
class Lot:
    id: int
    key: str
    acq_date: date
    qty: Decimal
    cost_eur: Decimal
    orig_qty: Decimal
    source_event: int
    needs_review: bool = False
    deferred_alloc_qty: Decimal = ZERO        # units of this lot holding a deferred loss
    deferred_amount: Decimal = ZERO           # deferred loss attached (positive number)


@dataclass
class Disposal:
    event_id: int
    date: date
    key: str
    kind: str
    name: str
    qty: Decimal
    proceeds_eur: Decimal
    cost_eur: Decimal
    gain_eur: Decimal
    category: str                     # gp | rcm_transmission | rcm_insurance
    consumed: list[tuple[int, Decimal, Decimal, date]]   # (lot_id, qty, cost, acq_date)
    deferred_loss: Decimal = ZERO     # loss deferred by anti-aplicación (positive)
    released_loss: Decimal = ZERO     # previously deferred loss released here (positive)
    account_country: str = "ES"
    account_name: str = ""
    needs_review: bool = False
    note: str = ""

    @property
    def computable_gain(self) -> Decimal:
        """Gain that enters the tax base this year."""
        return self.gain_eur + self.deferred_loss - self.released_loss


@dataclass
class LotsResult:
    disposals: list[Disposal]
    open_lots: dict[str, list[Lot]]
    warnings: list[str]


def _category(kind: str, rules: dict) -> str:
    if kind in rules["rcm_transmission_kinds"]:
        return "rcm_transmission"
    if kind in rules["rcm_insurance_kinds"]:
        return "rcm_insurance"
    return "gp"


ACQ_TYPES = {"buy", "opening_balance", "swap_in", "fund_transfer_in", "staking_reward", "airdrop"}
DISP_TYPES = {"sell", "swap_out", "maturity", "fund_transfer_out", "write_off"}


def compute_lots(events: list[TaxEvent], fx: FxFn) -> LotsResult:
    """FIFO across all accounts per key, then anti-aplicación deferrals."""
    rules = rules_for(date.today().year)
    order = {"split": 0, "opening_balance": 1, "fund_transfer_out": 2, "swap_out": 2, "sell": 3,
             "maturity": 3, "write_off": 3, "fund_transfer_in": 4, "swap_in": 4}
    evs = sorted([e for e in events if e.type in ACQ_TYPES | DISP_TYPES | {"split"}],
                 key=lambda e: (e.date, order.get(e.type, 5), e.id))
    lots: dict[str, list[Lot]] = defaultdict(list)
    all_lots: dict[int, Lot] = {}
    acquisitions: list[tuple[Lot, TaxEvent]] = []
    disposals: list[Disposal] = []
    warnings: list[str] = []
    pending_transfer: dict[str, list[tuple[Lot, Decimal]]] = {}
    lot_seq = 0

    def new_lot(ev: TaxEvent, qty: Decimal, cost: Decimal, acq: date | None = None) -> Lot:
        nonlocal lot_seq
        lot_seq += 1
        lot = Lot(lot_seq, ev.key, acq or ev.date, qty, cost, qty, ev.id, ev.needs_review)
        lots[ev.key].append(lot)
        all_lots[lot.id] = lot
        return lot

    def consume(key: str, qty: Decimal | None) -> list[tuple[Lot, Decimal, Decimal]]:
        out, remaining = [], qty
        for lot in lots[key]:
            if lot.qty <= ZERO:
                continue
            take = lot.qty if remaining is None else min(lot.qty, remaining)
            cost = lot.cost_eur * take / lot.qty if lot.qty else ZERO
            lot.cost_eur -= cost
            lot.qty -= take
            out.append((lot, take, cost))
            if remaining is not None:
                remaining -= take
                if remaining <= ZERO:
                    break
        if remaining is not None and remaining > D("0.00000001"):
            warnings.append(f"{key}: se transmiten {qty} unidades pero solo constan {qty - remaining} adquiridas. "
                            "Falta historial de compras (coste fiscal incompleto).")
        lots[key] = [lot for lot in lots[key] if lot.qty > ZERO]
        return out

    for ev in evs:
        if ev.type == "split":
            ratio = D(ev.quantity)
            if ratio > ZERO:
                for lot in lots[ev.key]:
                    lot.qty *= ratio
                    lot.orig_qty *= ratio
            for lot, _ in acquisitions:
                if lot.key == ev.key and lot.qty <= ZERO:
                    lot.orig_qty *= ratio
            continue
        if ev.type in ACQ_TYPES:
            if ev.type == "fund_transfer_in" and ev.link_id in pending_transfer:
                moved = pending_transfer.pop(ev.link_id)
                total_old = sum((q for _, q in moved), ZERO)
                new_total = D(ev.quantity) if ev.quantity else total_old
                for old_lot, q_old in moved:
                    q_new = new_total * q_old / total_old if total_old else ZERO
                    lot = new_lot(ev, q_new, old_lot.cost_eur, acq=old_lot.acq_date)
                    lot.needs_review = old_lot.needs_review
                continue
            cost = to_eur(ev, D(ev.amount) + D(ev.fee), fx)
            qty = D(ev.quantity) if ev.quantity is not None else ONE
            lot = new_lot(ev, qty, cost)
            acquisitions.append((lot, ev))
            continue
        # disposals
        if ev.type == "fund_transfer_out" and ev.transfer_eligible:
            consumed = consume(ev.key, D(ev.quantity) if ev.quantity is not None else None)
            pending_transfer[ev.link_id or f"ev{ev.id}"] = [
                (Lot(0, ev.key, lot.acq_date, q, c, q, lot.source_event, lot.needs_review), q)
                for lot, q, c in consumed]
            continue
        qty = D(ev.quantity) if ev.quantity is not None and ev.type != "maturity" else None
        consumed = consume(ev.key, qty)
        cost = sum((c for _, _, c in consumed), ZERO)
        proceeds = ZERO if ev.type == "write_off" else to_eur(ev, D(ev.amount) - D(ev.fee), fx)
        d = Disposal(ev.id, ev.date, ev.key, ev.kind, ev.name, sum((q for _, q, _ in consumed), ZERO),
                     proceeds, cost, proceeds - cost, _category(ev.kind, rules),
                     [(lot.id, q, c, lot.acq_date) for lot, q, c in consumed],
                     account_country=ev.account_country, account_name=ev.account_name,
                     needs_review=any(lot.needs_review for lot, _, _ in consumed))
        if ev.type == "fund_transfer_out":
            d.note = "Traspaso desde/hacia un producto no traspasable (p.ej. ETF): tributa como venta."
        elif ev.type == "swap_out":
            d.note = "Permuta de criptoactivos: tributa como transmisión."
        elif ev.type == "write_off":
            d.note = "Pérdida por impago: revisar requisitos del art. 14.2.k LIRPF antes de computarla."
        disposals.append(d)

    _apply_wash_sale_rule(disposals, acquisitions, all_lots, rules)
    return LotsResult(disposals, {k: v for k, v in lots.items() if v}, warnings)


def _apply_wash_sale_rule(disposals: list[Disposal], acquisitions: list[tuple[Lot, TaxEvent]],
                          all_lots: dict[int, Lot], rules: dict) -> None:
    """Defer losses when homogeneous securities were bought within the window and remain held;
    release them proportionally when those replacement units are later disposed of."""
    by_key: dict[str, list[tuple[Lot, TaxEvent]]] = defaultdict(list)
    for lot, ev in acquisitions:
        if ev.type in ("buy", "swap_in"):
            by_key[lot.key].append((lot, ev))
    allocated: dict[int, Decimal] = defaultdict(lambda: ZERO)
    deferrals: dict[int, list[tuple[Decimal, Decimal]]] = defaultdict(list)
    ordered = sorted(disposals, key=lambda x: (x.date, x.event_id))
    for d in ordered:
        if d.gain_eur >= ZERO or d.category != "gp" or d.qty <= ZERO:
            continue
        if d.kind == "crypto" and not rules.get("antiaplicacion_applies_to_crypto", False):
            continue
        cands = by_key.get(d.key, [])
        listed = cands[0][1].listed if cands else True
        months = rules["antiaplicacion_months_listed"] if listed else rules["antiaplicacion_months_unlisted"]
        lo, hi = d.date - relativedelta(months=months), d.date + relativedelta(months=months)
        sold_lot_ids = {lid for lid, _, _, _ in d.consumed}
        replacement, picks = ZERO, []
        for lot, ev in cands:
            if not (lo <= ev.date <= hi) or lot.id in sold_lot_ids:
                continue
            # units of this lot that were still held right after the loss sale
            consumed_before = sum((q for o in ordered if (o.date, o.event_id) < (d.date, d.event_id)
                                   for lid, q, _, _ in o.consumed if lid == lot.id), ZERO)
            free = lot.orig_qty - allocated[lot.id] - (consumed_before if ev.date <= d.date else ZERO)
            take = min(free, d.qty - replacement)
            if take <= ZERO:
                continue
            picks.append((lot.id, take))
            replacement += take
            if replacement >= d.qty:
                break
        if replacement <= ZERO:
            continue
        loss = -d.gain_eur
        deferred = loss * min(ONE, replacement / d.qty)
        d.deferred_loss = deferred
        d.note = (d.note + " " if d.note else "") + (
            f"Pérdida diferida por recompra de valores homogéneos en ±{months} meses (art. 33.5 LIRPF).")
        for lot_id, take in picks:
            allocated[lot_id] += take
            deferrals[lot_id].append((take, deferred * take / replacement))

    if not deferrals:
        return
    remaining = {lid: list(v) for lid, v in deferrals.items()}
    for d in ordered:
        for lot_id, q, _, _ in d.consumed:
            if lot_id not in remaining or q <= ZERO:
                continue
            left, new_list = q, []
            for units, amount in remaining[lot_id]:
                if left <= ZERO:
                    new_list.append((units, amount))
                    continue
                take = min(units, left)
                d.released_loss += amount * take / units
                left -= take
                if units - take > ZERO:
                    new_list.append((units - take, amount * (units - take) / units))
            remaining[lot_id] = new_list
    for lot_id, lst in remaining.items():
        lot = all_lots.get(lot_id)
        if lot is not None:
            lot.deferred_amount = sum((a for _, a in lst), ZERO)
            lot.deferred_alloc_qty = sum((u for u, _ in lst), ZERO)


# ── Year computation ─────────────────────────────────────────────────────────

INCOME_CATEGORY = {
    "dividend": "dividend", "interest": "interest", "coupon": "interest", "staking_reward": "interest",
    "rent": "rent",
}
SECURITY_KINDS = {"stock", "etf", "fund", "money_market_fund", "bond_fund", "bond", "bill"}


def compute_year(year: int, events: list[TaxEvent], fx: FxFn, carryforwards: list[dict] | None = None,
                 profile: dict | None = None, lots_result: LotsResult | None = None) -> dict:
    """Estimate the savings-base IRPF of one taxpayer for `year`.

    carryforwards: [{"origin_year", "kind": "gp"|"rcm", "amount"}] pending negative balances (positive numbers).
    profile: optional {"marginal_rate_general": %, "company_pension_contribution": €, "rent_contracts_new": bool}
    """
    rules = rules_for(year)
    profile = profile or {}
    lr = lots_result or compute_lots(events, fx)
    disposals = [d for d in lr.disposals if d.date.year == year]

    income_rows = []
    totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    general: dict[str, Decimal] = defaultdict(lambda: ZERO)
    withheld_es = ZERO
    dt_rows = []
    deductible_fees = ZERO
    for ev in events:
        if ev.date.year != year:
            continue
        if ev.type in INCOME_CATEGORY:
            cat = INCOME_CATEGORY[ev.type]
            gross = to_eur(ev, D(ev.amount), fx)
            w_es = to_eur(ev, D(ev.tax_es), fx)
            w_fx = to_eur(ev, D(ev.tax_foreign), fx)
            fee = to_eur(ev, D(ev.fee), fx)
            withheld_es += w_es
            row = {"date": ev.date, "type": ev.type, "category": cat, "name": ev.name, "gross": gross,
                   "withheld_es": w_es, "withheld_foreign": w_fx, "fee": fee,
                   "country": ev.source_country, "account": ev.account_name}
            income_rows.append(row)
            if cat == "rent":
                general["rent_gross"] += gross
                general["rent_expenses"] += fee
                continue
            totals[cat] += gross
            deductible_fees += fee
            if w_fx > ZERO:
                country = (ev.source_country or "").upper()
                treaty = D(rules["treaty_dividend_rates"].get(country, rules["treaty_default_rate"]))
                cap = gross * treaty / HUNDRED
                dt_rows.append({"date": ev.date, "name": ev.name, "country": country or "??", "gross": gross,
                                "withheld_foreign": w_fx, "treaty_rate": treaty, "treaty_cap": cap,
                                "recoverable_abroad": max(ZERO, w_fx - cap)})
        elif ev.type == "fee" and ev.kind in SECURITY_KINDS and ev.asset_id:
            deductible_fees += to_eur(ev, D(ev.amount), fx)  # gastos de administración y depósito
        elif ev.type == "airdrop":
            general["gp_no_transmission"] += to_eur(ev, D(ev.amount), fx)
        elif ev.type == "benefit" and ev.kind in rules["work_income_kinds"]:
            general["pension_benefits"] += to_eur(ev, D(ev.amount), fx)
            withheld_es += to_eur(ev, D(ev.tax_es), fx)
        elif ev.type == "contribution" and ev.kind in rules["work_income_kinds"]:
            general["pension_contributions"] += to_eur(ev, D(ev.amount), fx)
        elif ev.type in ("sell", "maturity", "benefit"):
            withheld_es += to_eur(ev, D(ev.tax_es), fx)

    rcm_transmission = sum((d.computable_gain for d in disposals
                            if d.category in ("rcm_transmission", "rcm_insurance")), ZERO)
    rcm_net = totals["dividend"] + totals["interest"] + rcm_transmission - deductible_fees

    gp_rows = [d for d in disposals if d.category == "gp"]
    gp_gains = sum((d.computable_gain for d in gp_rows if d.computable_gain > ZERO), ZERO)
    gp_losses = sum((-d.computable_gain for d in gp_rows if d.computable_gain < ZERO), ZERO)
    gp_net = gp_gains - gp_losses

    comp = compensate(year, gp_net, rcm_net, carryforwards or [], rules)
    base = comp["base_ahorro"]
    cuota = apply_scale(base, rules["savings_brackets"])
    avg_rate = (cuota / base) if base > ZERO else ZERO

    dt_total = ZERO
    for r in dt_rows:
        allowed = min(r["withheld_foreign"], r["treaty_cap"], r["gross"] * avg_rate)
        r["deductible"] = allowed
        dt_total += allowed
    dt_total = min(dt_total, cuota)

    rent_red = D(rules["rent_reduction_pct_new_contracts"] if profile.get("rent_contracts_new", True)
                 else rules["rent_reduction_pct_legacy"])
    rent_net = general["rent_gross"] - general["rent_expenses"]
    rent_taxable = rent_net * (ONE - rent_red / HUNDRED) if rent_net > ZERO else rent_net
    pension_limit = D(rules["pension_limit_individual"]) + min(
        D(profile.get("company_pension_contribution", 0)), D(rules["pension_limit_company_extra"]))
    pension_reduction = min(general["pension_contributions"], pension_limit)
    pension_saving = pension_reduction * D(profile.get("marginal_rate_general", 0)) / HUNDRED

    pending_deferred = sum((lot.deferred_amount for lots in lr.open_lots.values() for lot in lots), ZERO)
    warnings = list(lr.warnings)
    if any(d.needs_review for d in disposals):
        warnings.append("Hay transmisiones con lotes marcados para revisar (fecha o coste de adquisición dudosos).")
    return {
        "year": year,
        "rules": {"rules_year": rules["rules_year"], "verified": rules.get("verified", False),
                  "sources": rules.get("sources", []), "foral_supported": rules.get("foral_supported", False),
                  "savings_brackets": rules["savings_brackets"]},
        "rcm": {"dividends": totals["dividend"], "interest": totals["interest"],
                "transmission": rcm_transmission, "deductible_expenses": deductible_fees, "net": rcm_net},
        "gp": {"gains": gp_gains, "losses": gp_losses, "net": gp_net,
               "deferred_this_year": sum((d.deferred_loss for d in gp_rows), ZERO),
               "released_this_year": sum((d.released_loss for d in gp_rows), ZERO),
               "pending_deferred_total": pending_deferred},
        "compensation": comp,
        "base_ahorro": base,
        "cuota_ahorro": cuota,
        "average_rate_pct": avg_rate * HUNDRED,
        "double_taxation": {"rows": dt_rows, "deduction": dt_total,
                            "recoverable_abroad": sum((r["recoverable_abroad"] for r in dt_rows), ZERO)},
        "withholdings": withheld_es,
        "result_estimate": cuota - dt_total - withheld_es,
        "general_base_items": {
            "rent_gross": general["rent_gross"], "rent_expenses": general["rent_expenses"],
            "rent_reduction_pct": rent_red, "rent_taxable": rent_taxable,
            "pension_benefits": general["pension_benefits"],
            "pension_contributions": general["pension_contributions"],
            "pension_reduction": pension_reduction, "pension_limit": pension_limit,
            "pension_estimated_saving": pension_saving,
            "gp_no_transmission": general["gp_no_transmission"],
        },
        "income_rows": income_rows,
        "disposals": disposals,
        "warnings": warnings,
    }


def compensate(year: int, gp_net: Decimal, rcm_net: Decimal, carryforwards: list[dict], rules: dict) -> dict:
    """Art. 49 LIRPF integration and offsetting in the savings base."""
    pct = D(rules["cross_offset_pct"]) / HUNDRED
    max_age = int(rules["carryforward_years"])
    pending = sorted([dict(c, amount=D(c["amount"])) for c in carryforwards
                      if 0 < year - int(c["origin_year"]) <= max_age and D(c["amount"]) > ZERO],
                     key=lambda c: int(c["origin_year"]))
    log: list[dict] = []
    gp, rcm = D(gp_net), D(rcm_net)
    cross_room_rcm = rcm * pct if rcm > ZERO else ZERO   # capacity of positive RCM to absorb GP losses
    cross_room_gp = gp * pct if gp > ZERO else ZERO      # capacity of positive GP to absorb RCM losses

    if gp < ZERO and rcm > ZERO:
        use = min(-gp, cross_room_rcm)
        gp, rcm, cross_room_rcm = gp + use, rcm - use, cross_room_rcm - use
        log.append({"step": "Saldo negativo de ganancias/pérdidas compensado con RCM (límite 25 %)", "amount": use})
    if rcm < ZERO and gp > ZERO:
        use = min(-rcm, cross_room_gp)
        rcm, gp, cross_room_gp = rcm + use, gp - use, cross_room_gp - use
        log.append({"step": "Saldo negativo de RCM compensado con ganancias (límite 25 %)", "amount": use})

    used = []
    for c in pending:
        amt = c["amount"]
        if c["kind"] == "gp":
            same = min(amt, max(ZERO, gp))
            gp -= same
            amt -= same
            cross = min(amt, cross_room_rcm, max(ZERO, rcm))
            rcm -= cross
            cross_room_rcm -= cross
            amt -= cross
        else:
            same = min(amt, max(ZERO, rcm))
            rcm -= same
            amt -= same
            cross = min(amt, cross_room_gp, max(ZERO, gp))
            gp -= cross
            cross_room_gp -= cross
            amt -= cross
        applied = c["amount"] - amt
        if applied > ZERO:
            used.append({"origin_year": c["origin_year"], "kind": c["kind"], "applied": applied, "left": amt})
            log.append({"step": f"Compensado saldo negativo {c['kind'].upper()} de {c['origin_year']}", "amount": applied})
        c["left"] = amt

    new_carry = []
    for c in pending:
        if c["left"] > ZERO and year - int(c["origin_year"]) < max_age:
            new_carry.append({"origin_year": c["origin_year"], "kind": c["kind"], "amount": c["left"]})
        elif c["left"] > ZERO:
            log.append({"step": f"Saldo {c['kind'].upper()} de {c['origin_year']} caduca sin compensar",
                        "amount": c["left"]})
    if gp < ZERO:
        new_carry.append({"origin_year": year, "kind": "gp", "amount": -gp})
        gp = ZERO
    if rcm < ZERO:
        new_carry.append({"origin_year": year, "kind": "rcm", "amount": -rcm})
        rcm = ZERO
    return {"gp_after": gp, "rcm_after": rcm, "base_ahorro": gp + rcm, "carryforwards_used": used,
            "carryforwards_out": new_carry, "log": log}


# ── Patrimonio / Solidaridad ─────────────────────────────────────────────────

def wealth_tax(year: int, gross_assets: Decimal, debts: Decimal, habitual_home_value: Decimal,
               exempt_assets: Decimal, bonus_pct: Decimal = ZERO, exempt_minimum: Decimal | None = None) -> dict:
    """Impuesto sobre el Patrimonio (escala estatal) + Impuesto Temporal de Solidaridad (estimación)."""
    r = rules_for(year)
    home_ex = min(D(habitual_home_value), D(r["patrimonio_habitual_home_exempt"]))
    base_imponible = max(ZERO, D(gross_assets) - home_ex - D(exempt_assets) - D(debts))
    minimum = D(exempt_minimum) if exempt_minimum is not None else D(r["patrimonio_exempt_minimum"])
    base_liquidable = max(ZERO, base_imponible - minimum)
    cuota_ip = apply_scale(base_liquidable, r["patrimonio_state_scale"])
    cuota_ip_after_bonus = cuota_ip * (ONE - D(bonus_pct) / HUNDRED)
    cuota_its = apply_scale(base_liquidable, r["solidaridad_scale"])
    its = max(ZERO, cuota_its - cuota_ip_after_bonus)
    must_file = cuota_ip > ZERO or D(gross_assets) > D(r["patrimonio_filing_gross_threshold"])
    return {"gross_assets": D(gross_assets), "habitual_home_exempt": home_ex, "exempt_assets": D(exempt_assets),
            "debts": D(debts), "base_imponible": base_imponible, "exempt_minimum": minimum,
            "base_liquidable": base_liquidable, "cuota_ip_state_scale": cuota_ip, "bonus_pct": D(bonus_pct),
            "cuota_ip": cuota_ip_after_bonus, "cuota_solidaridad": its, "must_file_714": must_file,
            "note": "Estimación con escala estatal; muchas CCAA tienen escala, mínimo exento y bonificaciones "
                    "propias. No incluye el límite conjunto de cuotas IRPF+IP (art. 31 LIP)."}

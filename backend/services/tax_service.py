"""Tax service: bridges the ledger (DB) and the pure tax engine, per taxpayer.

Every figure is an ESTIMATE for preparation and record keeping ("registro y acopio"), not a filing.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from db import SessionLocal
from domain.money import D, ONE, ZERO
from models import (Account, Asset, Document, Filing720, TaxCarryforward, TaxYearProfile, Transaction, User)
from services import fx as fxs
from services.valuation import Book
from tax.engine import TaxEvent, compute_lots, compute_year, rules_for, wealth_tax

TAX_TX_TYPES = {"buy", "sell", "opening_balance", "swap_in", "swap_out", "fund_transfer_in", "fund_transfer_out",
                "staking_reward", "airdrop", "maturity", "write_off", "split", "dividend", "interest", "coupon",
                "rent", "fee", "contribution", "benefit"}
FOREIGN_ACCOUNT_TYPES_720_ACCOUNTS = {"checking", "savings", "broker", "fund_platform", "cash", "crowdlending"}
SECURITIES_KINDS = {"stock", "etf", "fund", "money_market_fund", "bond_fund", "bond", "bill", "insurance", "p2p",
                    "private_equity"}


def _user_shares(user: User) -> dict[int, Decimal]:
    accs = SessionLocal.execute(select(Account).where(Account.household_id == user.household_id)).scalars()
    out = {}
    for a in accs:
        owners = {o.user_id: o.share for o in a.owners}
        out[a.id] = owners.get(user.id, ZERO) if owners else ONE
    return out


def build_events(user: User) -> list[TaxEvent]:
    shares = _user_shares(user)
    accounts = {a.id: a for a in SessionLocal.execute(
        select(Account).where(Account.household_id == user.household_id)).scalars()}
    txs = SessionLocal.execute(select(Transaction).where(Transaction.household_id == user.household_id,
                                                         Transaction.type.in_(TAX_TX_TYPES))).unique().scalars()
    events = []
    for t in txs:
        share = shares.get(t.account_id, ZERO)
        if share == ZERO:
            continue
        a: Asset | None = t.asset
        acc = accounts[t.account_id]
        if a is None:
            if t.type in ("interest", "fee"):   # account-level interest (cuenta remunerada) or bank fees
                key, kind, name = f"account:{acc.id}", "cash", acc.name
            else:
                continue
        else:
            key, kind, name = a.tax_key, a.kind, a.name
        # opening balances of cash accounts are not acquisitions
        if t.type == "opening_balance" and a is None:
            continue
        scale = share if t.type != "split" else ONE
        events.append(TaxEvent(
            id=t.id, date=t.date, type=t.type, key=key, kind=kind, name=name,
            quantity=(D(t.quantity) * scale) if t.quantity is not None and t.type != "split" else t.quantity,
            amount=D(t.amount) * scale, fee=D(t.fee) * scale, tax_es=D(t.tax_withheld) * scale,
            tax_foreign=D(t.tax_withheld_foreign) * scale, currency=t.currency, fx_rate=t.fx_rate,
            source_country=t.source_country or (a.country if a else None), link_id=t.link_id,
            listed=a.listed if a else True, transfer_eligible=a.transfer_eligible if a else False,
            account_country=acc.country, account_name=acc.name,
            needs_review=bool(t.needs_review or (a and a.needs_review)), asset_id=a.id if a else None,
            params=(a.params or {}) if a else {}))
    return events


def carryforwards(user: User) -> list[dict]:
    rows = SessionLocal.execute(select(TaxCarryforward).where(TaxCarryforward.user_id == user.id)).scalars()
    return [{"id": r.id, "origin_year": r.origin_year, "kind": r.kind, "amount": r.amount, "notes": r.notes}
            for r in rows]


def profile(user: User, year: int) -> TaxYearProfile:
    p = SessionLocal.execute(select(TaxYearProfile).where(TaxYearProfile.user_id == user.id,
                                                          TaxYearProfile.year == year)).scalar()
    if p is None:
        p = TaxYearProfile(user_id=user.id, year=year, data={}, checklist={})
        SessionLocal.add(p)
        SessionLocal.flush()
    return p


def year_report(user: User, year: int) -> dict:
    events = build_events(user)
    lr = compute_lots(events, fxs.eur_per)
    # carryforwards: user-entered for years before the first ledger year + engine-generated chain
    manual = carryforwards(user)
    chain = _carry_chain(year, events, lr, manual, profile(user, year).data or {})
    res = compute_year(year, events, fxs.eur_per, chain, profile(user, year).data or {}, lr)
    res["open_lots"] = [
        {"key": k, "name": next((e.name for e in events if e.key == k), k), "acq_date": lot.acq_date,
         "qty": lot.qty, "cost_eur": lot.cost_eur, "deferred_loss": lot.deferred_amount,
         "needs_review": lot.needs_review}
        for k, lots in lr.open_lots.items() for lot in lots if not k.startswith("account:")]
    res["carryforwards_in"] = chain
    res["casillas"] = rules_for(year)["casillas"]
    res["tax_residence"] = user.tax_residence
    if user.tax_residence in ("ES-NA", "ES-PV", "ES-BI", "ES-SS", "ES-VI"):
        res["warnings"].append("Residencia en territorio foral: el motor usa la normativa de territorio común; "
                               "las escalas y reglas forales NO están soportadas.")
    return res


def _carry_chain(year: int, events, lr, manual: list[dict], prof: dict) -> list[dict]:
    """Carryforwards entering `year`: manual pending balances + negative balances generated by the
    ledger in previous years (computed sequentially)."""
    years = sorted({e.date.year for e in events if e.date.year < year})
    pending = [dict(c) for c in manual if c["origin_year"] < (years[0] if years else year)]
    for y in years:
        r = compute_year(y, events, fxs.eur_per, pending, prof, lr)
        pending = r["compensation"]["carryforwards_out"]
    # manual entries for years inside the ledger range are added as well (user override)
    if years:
        pending += [dict(c) for c in manual if years[0] <= c["origin_year"] < year]
    return pending


# ── Modelo 720 / 721 ─────────────────────────────────────────────────────────

def models_720_721(user: User, year: int) -> dict:
    rules = rules_for(year)
    dec31 = date(year, 12, 31)
    book = Book(SessionLocal, user.household_id, base="EUR", user_id=user.id)
    s31 = book.summary(dec31, live=False)
    # average Q4 balance for accounts (approximated with month-end balances Oct–Dec)
    q4_dates = [date(year, 10, 31), date(year, 11, 30), dec31]
    q4 = [book.holdings(d, live=False) for d in q4_dates]
    cats = {"accounts": defaultdict(lambda: {"dec31": ZERO, "q4_avg": ZERO}),
            "securities": defaultdict(lambda: ZERO), "real_estate": defaultdict(lambda: ZERO),
            "crypto": defaultdict(lambda: ZERO)}
    for c in s31["cash"]:
        if c["account_country"] != "ES" and c["account_type"] in FOREIGN_ACCOUNT_TYPES_720_ACCOUNTS:
            cats["accounts"][c["account_name"]]["dec31"] += c["value_base"]
    for h in q4:
        for c in h["cash"]:
            if c["account_country"] != "ES" and c["account_type"] in FOREIGN_ACCOUNT_TYPES_720_ACCOUNTS:
                cats["accounts"][c["account_name"]]["q4_avg"] += c["value_base"] / D(len(q4))
    for r in s31["holdings"]:
        if r["is_liability"] or r["value_base"] <= ZERO:
            continue
        acc = book.accounts[r["account_id"]]
        if r["kind"] == "crypto":
            if acc.country != "ES" and acc.type == "crypto_exchange":
                cats["crypto"][r["name"]] += r["value_base"]
        elif r["kind"] == "real_estate":
            if (r["country"] or "ES") != "ES":
                cats["real_estate"][r["name"]] += r["value_base"]
        elif r["kind"] in SECURITIES_KINDS and acc.country != "ES":
            cats["securities"][f"{r['name']} ({acc.name})"] += r["value_base"]

    def total(cat):
        if cat == "accounts":
            return sum((max(v["dec31"], v["q4_avg"]) for v in cats["accounts"].values()), ZERO)
        return sum(cats[cat].values(), ZERO)

    prev = {(f.model, f.category): f for f in SessionLocal.execute(
        select(Filing720).where(Filing720.user_id == user.id, Filing720.year < year)
        .order_by(Filing720.year)).scalars()}
    results = {}
    for model, cat_list, threshold in (("720", ("accounts", "securities", "real_estate"), rules["m720_threshold"]),
                                       ("721", ("crypto",), rules["m721_threshold"])):
        rows = []
        for cat in cat_list:
            t = total(cat)
            last = prev.get((model, cat))
            reason = None
            must = False
            if last is None:
                must = t > D(threshold)
                reason = f"Valor conjunto {t:.2f} € {'>' if must else '≤'} {threshold} €"
            else:
                inc = t - D(last.declared_value)
                must = inc > D(rules["m720_increase_threshold"])
                reason = (f"Último declarado ({last.year}): {D(last.declared_value):.2f} €; incremento {inc:.2f} € "
                          f"{'>' if must else '≤'} {rules['m720_increase_threshold']} €")
            detail = ({k: {"dec31": v["dec31"], "q4_avg": v["q4_avg"]} for k, v in cats["accounts"].items()}
                      if cat == "accounts" else dict(cats[cat]))
            rows.append({"category": cat, "total": t, "must_file": must, "reason": reason, "detail": detail,
                         "last_declared": {"year": last.year, "value": last.declared_value} if last else None})
        results[model] = {"rows": rows, "must_file": any(r["must_file"] for r in rows),
                          "deadline": f"31/03/{year + 1}"}
    results["notes"] = [
        "Sólo computan bienes situados/depositados en entidades extranjeras (país de la cuenta ≠ ES).",
        "Cuentas: se declaran saldo a 31/12 y saldo medio del 4º trimestre (aquí aproximado con saldos de fin de mes).",
        "721: sólo monedas virtuales custodiadas por terceros en el extranjero; los monederos propios no computan.",
        "Si vendes/cancelas un bien ya declarado también puede existir obligación de declarar. Verifica con la AEAT.",
    ]
    return results


# ── Patrimonio ───────────────────────────────────────────────────────────────

def wealth(user: User, year: int) -> dict:
    book = Book(SessionLocal, user.household_id, base="EUR", user_id=user.id)
    s = book.summary(date(year, 12, 31), live=False)
    home = exempt = ZERO
    for r in s["holdings"]:
        if r["is_liability"]:
            continue
        a = book.assets[r["asset_id"]]
        if a.kind == "real_estate" and (a.params or {}).get("is_habitual"):
            home += r["value_base"]
        if a.kind in ("pension",):
            exempt += r["value_base"]
    prof = profile(user, year).data or {}
    res = wealth_tax(year, s["assets_total"], s["liabilities_total"], home, exempt,
                     D(prof.get("patrimonio_bonus_pct", 0)),
                     D(prof["patrimonio_exempt_minimum"]) if prof.get("patrimonio_exempt_minimum") else None)
    res["valuation_note"] = ("Valores a 31/12 del libro mayor. La ley valora acciones cotizadas por la media del "
                             "4º trimestre, cuentas por el mayor entre saldo a 31/12 y saldo medio del trimestre, "
                             "e inmuebles por el mayor entre valor catastral, comprobado o de adquisición.")
    return res


# ── Checklist documental ─────────────────────────────────────────────────────

def checklist(user: User, year: int) -> list[dict]:
    hh = user.household_id
    accounts = SessionLocal.execute(select(Account).where(Account.household_id == hh, Account.archived.is_(False))).scalars().all()
    assets = SessionLocal.execute(select(Asset).where(Asset.household_id == hh)).scalars().all()
    docs = SessionLocal.execute(select(Document).where(Document.household_id == hh,
                                                       Document.tax_year == year)).scalars().all()
    prof = profile(user, year)
    state = prof.checklist or {}
    items = [{"key": "aeat_datos_fiscales", "title": f"Datos fiscales AEAT {year}",
              "help": "Descárgalos en la sede electrónica (Renta Web) y contrasta con este informe."},
             {"key": "renta_anterior", "title": f"Declaración de la renta {year - 1}",
              "help": "Para comprobar saldos negativos pendientes de compensar."}]
    for a in accounts:
        items.append({"key": f"cert_account_{a.id}", "title": f"Certificado fiscal {year} — {a.name}",
                      "help": "Información fiscal anual de la entidad (intereses, dividendos, retenciones, ventas).",
                      "account_id": a.id})
        if a.country != "ES" and a.type in ("broker", "fund_platform", "crypto_exchange", "savings", "checking"):
            items.append({"key": f"foreign_{a.id}", "title": f"Informe anual de cuenta extranjera — {a.name}",
                          "help": "Necesario para los modelos 720/721 y para la doble imposición.", "account_id": a.id})
    for a in assets:
        if a.kind == "real_estate":
            items.append({"key": f"ibi_{a.id}", "title": f"Recibo IBI {year} — {a.name}",
                          "help": "Valor catastral (imputación de rentas / patrimonio).", "asset_id": a.id})
            if (a.params or {}).get("rented"):
                items.append({"key": f"rent_{a.id}", "title": f"Contrato y gastos de alquiler {year} — {a.name}",
                              "help": "Ingresos, gastos deducibles, amortización.", "asset_id": a.id})
        if a.kind == "pension":
            items.append({"key": f"pension_{a.id}", "title": f"Certificado de aportaciones {year} — {a.name}",
                          "asset_id": a.id, "help": "Reducción en base imponible general."})
        if a.kind in ("mortgage",) and (a.params or {}).get("habitual_pre2013"):
            items.append({"key": f"mortgage_{a.id}", "title": f"Certificado de hipoteca {year} — {a.name}",
                          "asset_id": a.id, "help": "Deducción por vivienda habitual (régimen transitorio)."})
    by_key = defaultdict(list)
    for d in docs:
        if d.checklist_key:
            by_key[d.checklist_key].append({"id": d.id, "title": d.title})
    for it in items:
        st = state.get(it["key"], {})
        it["done"] = bool(st.get("done")) or bool(by_key.get(it["key"]))
        it["notes"] = st.get("notes")
        it["documents"] = by_key.get(it["key"], [])
    return items


def renta_summary(user: User, year: int) -> dict:
    """Group the year report by Renta Web sections (orientative)."""
    r = year_report(user, year)
    cas = r["casillas"]
    disp = r["disposals"]

    def sect(kinds):
        rows = [d for d in disp if d.kind in kinds and d.category == "gp"]
        return {"count": len(rows), "proceeds": sum((d.proceeds_eur for d in rows), ZERO),
                "cost": sum((d.cost_eur for d in rows), ZERO),
                "computable": sum((d.computable_gain for d in rows), ZERO)}

    return {
        "year": year,
        "sections": [
            {**cas["interest"], "amount": r["rcm"]["interest"]},
            {**cas["dividend"], "amount": r["rcm"]["dividends"]},
            {**cas["rcm_transmission"], "amount": r["rcm"]["transmission"]},
            {**cas["fund_gains"], **sect({"fund", "money_market_fund", "bond_fund"})},
            {**cas["stock_gains"], **sect({"stock", "etf"})},
            {**cas["crypto_gains"], **sect({"crypto"})},
            {**cas["other_gains"], **sect({"commodity", "real_estate", "private_equity", "collectible", "vehicle",
                                            "other", "p2p", "loan_given"})},
            {**cas["double_taxation"], "amount": r["double_taxation"]["deduction"]},
            {**cas["rent"], "amount": r["general_base_items"]["rent_taxable"]},
            {**cas["pension_contribution"], "amount": r["general_base_items"]["pension_reduction"]},
            {**cas["pension_benefit"], "amount": r["general_base_items"]["pension_benefits"]},
        ],
        "withholdings": r["withholdings"],
        "report": r,
    }

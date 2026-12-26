"""Insights: passive income history & forecast (C6), financial calendar (C7), fees/TER (C9),
ETF/fund look-through (C10)."""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta
from sqlalchemy import select

from config import Config
from db import SessionLocal
from domain import fixed_income as fi
from domain.money import D, ZERO, HUNDRED
from models import Goal, RecurringContribution, Transaction
from services import fx as fxs
from services.valuation import Book

log = logging.getLogger(__name__)
INCOME_TYPES = ("dividend", "interest", "coupon", "rent", "staking_reward")


def passive_income(book: Book, year: int | None = None) -> dict:
    """Gross/net income by month and type in base currency."""
    months: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    by_asset: dict[str, float] = defaultdict(float)
    totals = defaultdict(lambda: ZERO)
    for t in book.txs:
        if t.type not in INCOME_TYPES or (year and t.date.year != year):
            continue
        share = book.share.get(t.account_id, D(1))
        gross = book.to_base(D(t.amount), t.currency, t.date) * share
        net = book.to_base(D(t.amount) - D(t.tax_withheld) - D(t.tax_withheld_foreign) - D(t.fee),
                           t.currency, t.date) * share
        m = t.date.strftime("%Y-%m")
        months[m][t.type] += float(gross)
        months[m]["net"] += float(net)
        name = t.asset.name if t.asset else book.accounts[t.account_id].name
        by_asset[name] += float(gross)
        totals["gross"] += gross
        totals["net"] += net
        totals[t.type] += gross
    return {"months": [{"month": m, **v} for m, v in sorted(months.items())],
            "by_source": sorted(({"name": k, "amount": v} for k, v in by_asset.items()), key=lambda r: -r["amount"]),
            "totals": dict(totals)}


def income_forecast(book: Book, months_ahead: int = 12) -> dict:
    """Projected passive income for the next N months:
    * dividends: trailing-12-month dividends per asset repeated on the same months (scaled by current qty)
    * savings accounts: balance × TAE monthly
    * deposits: interest at maturity (or monthly if periodic)
    * bonds: coupon schedule; bills: face − cost at maturity
    * rent: trailing-12m per property."""
    today = date.today()
    end = today + relativedelta(months=months_ahead)
    h = book.holdings(today)
    rows: list[dict] = []
    hold_by_id = {r["asset_id"]: r for r in h["assets"]}
    lg = h["ledger"]
    # trailing dividends / rent
    trailing_start = today - relativedelta(months=12)
    for t in book.txs:
        if t.type not in ("dividend", "rent", "staking_reward") or t.date < trailing_start or not t.asset_id:
            continue
        hold = hold_by_id.get(t.asset_id)
        if not hold or hold["closed"]:
            continue
        future = t.date + relativedelta(months=12)
        if today < future <= end:
            amt = book.to_base(D(t.amount), t.currency, today) * book.share.get(t.account_id, D(1))
            if t.type == "dividend" and t.quantity and hold["quantity"]:
                amt = amt * D(hold["quantity"]) / D(t.quantity)
            rows.append({"date": future, "type": t.type, "name": hold["name"], "amount": amt, "basis": "últimos 12 meses"})
    # savings accounts interest
    for c in h["cash"]:
        tae = c.get("tae")
        if tae and c["value_base"] > 0:
            monthly = fi.savings_period_interest(c["value_base"], tae, 1)
            for i in range(1, months_ahead + 1):
                rows.append({"date": (today.replace(day=1) + relativedelta(months=i)), "type": "interest",
                             "name": c["account_name"], "amount": monthly, "basis": f"TAE {tae} %"})
    for a in book.assets.values():
        hold = hold_by_id.get(a.id)
        if not hold or hold["closed"]:
            continue
        p = a.params or {}
        if a.kind == "deposit" and p.get("maturity_date"):
            mat = date.fromisoformat(p["maturity_date"])
            pos = lg.positions.get(a.id)
            principal = pos.cost if pos else ZERO
            start = date.fromisoformat(p["start_date"]) if p.get("start_date") else (pos.first_date if pos else today)
            if today < mat <= end:
                interest = fi.deposit_interest(principal, p.get("tae", 0), start, mat, p.get("compounding", "annual"))
                rows.append({"date": mat, "type": "interest", "name": a.name,
                             "amount": book.to_base(interest, a.currency, today), "basis": "depósito al vencimiento"})
        elif a.kind == "bond" and p.get("maturity_date"):
            face = D(p.get("face_value", 1000)) * D(hold["quantity"] or 1)
            for c in fi.bond_coupon_schedule(face, p.get("coupon_rate", 0), int(p.get("frequency", 1)),
                                             date.fromisoformat(p["maturity_date"]), today, end):
                if c["type"] == "coupon":
                    rows.append({"date": c["date"], "type": "coupon", "name": a.name,
                                 "amount": book.to_base(c["amount"], a.currency, today), "basis": "calendario de cupones"})
        elif a.kind == "bill" and p.get("maturity_date"):
            mat = date.fromisoformat(p["maturity_date"])
            if today < mat <= end:
                face = D(p.get("face_value", 1000)) * D(hold["quantity"] or 1)
                gain = face - D(hold["cost_base"])
                rows.append({"date": mat, "type": "interest", "name": a.name, "amount": gain,
                             "basis": "rendimiento implícito de la Letra"})
    by_month: dict[str, float] = defaultdict(float)
    for r in rows:
        by_month[r["date"].strftime("%Y-%m")] += float(r["amount"])
    total = sum(by_month.values())
    return {"rows": sorted(rows, key=lambda r: r["date"]),
            "by_month": [{"month": m, "amount": v} for m, v in sorted(by_month.items())],
            "total": total, "monthly_avg": total / months_ahead if months_ahead else 0,
            "net_estimate": total * 0.81, "note": "Estimación bruta; neto aproximado con retención del 19 %."}


def calendar(book: Book, start: date, end: date) -> list[dict]:
    events: list[dict] = []
    h = book.holdings(date.today())
    hold_by_id = {r["asset_id"]: r for r in h["assets"]}
    for a in book.assets.values():
        p = a.params or {}
        hold = hold_by_id.get(a.id)
        active = hold is not None and not hold["closed"]
        if p.get("maturity_date") and active:
            mat = date.fromisoformat(p["maturity_date"])
            if start <= mat <= end:
                events.append({"date": mat, "type": "maturity", "title": f"Vencimiento: {a.name}",
                               "asset_id": a.id, "amount": hold["value_base"] if hold else None})
        if a.kind == "bond" and p.get("maturity_date") and active:
            face = D(p.get("face_value", 1000)) * D(hold["quantity"] or 1)
            for c in fi.bond_coupon_schedule(face, p.get("coupon_rate", 0), int(p.get("frequency", 1)),
                                             date.fromisoformat(p["maturity_date"]), start - timedelta(days=1), end):
                if c["type"] == "coupon":
                    events.append({"date": c["date"], "type": "coupon", "title": f"Cupón {a.name}",
                                   "asset_id": a.id, "amount": c["amount"]})
        if a.kind in ("mortgage", "loan"):
            sched = book.loan_schedule(a)
            for row in (sched or []):
                if start <= row["date"] <= end:
                    events.append({"date": row["date"], "type": "loan_payment", "title": f"Cuota {a.name}",
                                   "asset_id": a.id, "amount": row["payment"]})
            for rc in p.get("rate_changes", []):
                d = date.fromisoformat(rc["date"])
                if start <= d <= end:
                    events.append({"date": d, "type": "rate_review", "title": f"Revisión de tipo {a.name}",
                                   "asset_id": a.id})
    # expected dividends (same date as last year)
    for t in book.txs:
        if t.type == "dividend" and t.asset_id:
            nd = t.date + relativedelta(years=1)
            hold = hold_by_id.get(t.asset_id)
            if start <= nd <= end and hold and not hold["closed"]:
                events.append({"date": nd, "type": "dividend_expected", "title": f"Dividendo previsto {hold['name']}",
                               "asset_id": t.asset_id, "estimated": True})
    # earnings / ex-dividend dates from Yahoo for directly held stocks
    if not Config.OFFLINE:
        for r in h["assets"]:
            if r["kind"] == "stock" and r["symbol"] and not r["closed"]:
                for ev in _yahoo_calendar(r["symbol"]):
                    if start <= ev["date"] <= end:
                        events.append({**ev, "title": f"{ev['title']} {r['name']}", "asset_id": r["asset_id"]})
    # recurring contributions
    for rc in SessionLocal.execute(select(RecurringContribution).where(
            RecurringContribution.household_id == book.household_id, RecurringContribution.active.is_(True))).scalars():
        step = {"weekly": relativedelta(weeks=1), "monthly": relativedelta(months=1),
                "quarterly": relativedelta(months=3), "yearly": relativedelta(years=1)}[rc.frequency]
        d = rc.start_date
        while d <= end and (not rc.end_date or d <= rc.end_date):
            if d >= start:
                events.append({"date": d, "type": "contribution", "title": f"Aportación periódica {rc.notes or ''}".strip(),
                               "amount": rc.amount, "asset_id": rc.asset_id})
            d += step
    # goals deadlines
    for g in SessionLocal.execute(select(Goal).where(Goal.household_id == book.household_id)).scalars():
        if g.target_date and start <= g.target_date <= end:
            events.append({"date": g.target_date, "type": "goal", "title": f"Fecha objetivo: {g.name}"})
    events += tax_deadlines(start, end)
    return sorted(events, key=lambda e: e["date"])


_YCAL: dict[str, tuple[float, list]] = {}


def _yahoo_calendar(symbol: str) -> list[dict]:
    cached = _YCAL.get(symbol)
    if cached and time.time() - cached[0] < 86400:
        return cached[1]
    out = []
    try:
        import yfinance as yf
        cal = yf.Ticker(symbol).calendar or {}
        for key, title in (("Earnings Date", "Resultados"), ("Ex-Dividend Date", "Ex-dividendo"),
                           ("Dividend Date", "Pago de dividendo")):
            v = cal.get(key)
            vals = v if isinstance(v, list) else [v]
            for d in vals:
                if isinstance(d, date):
                    out.append({"date": d, "type": "earnings" if key == "Earnings Date" else "dividend_date",
                                "title": title})
    except Exception as exc:
        log.debug("calendar %s: %s", symbol, exc)
    _YCAL[symbol] = (time.time(), out)
    return out


def tax_deadlines(start: date, end: date) -> list[dict]:
    out = []
    for y in range(start.year - 1, end.year + 1):
        items = [
            (date(y + 1, 3, 31), "Fin plazo Modelos 720 y 721 (bienes en el extranjero / cripto)"),
            (date(y + 1, 4, 2), f"Inicio aprox. campaña de la Renta {y} (Renta Web)"),
            (date(y + 1, 6, 25), f"Fin plazo Renta {y} con domiciliación (aprox.)"),
            (date(y + 1, 6, 30), f"Fin plazo Renta {y} y Patrimonio (Modelo 714)"),
            (date(y + 1, 11, 5), f"2º plazo IRPF {y} si se fraccionó (aprox.)"),
            (date(y, 12, 31), f"Último día para aportar al plan de pensiones y realizar pérdidas en {y}"),
        ]
        for d, title in items:
            if start <= d <= end:
                out.append({"date": d, "type": "tax_deadline", "title": title, "estimated": True})
    return out


def fees_report(book: Book) -> dict:
    """Fees paid (explicit) per year and TER drag on current holdings (C9)."""
    by_year: dict[int, dict] = defaultdict(lambda: {"trading": 0.0, "custody": 0.0, "other": 0.0,
                                                    "loan_interest": 0.0})
    for t in book.txs:
        share = book.share.get(t.account_id, D(1))
        if t.type == "fee":
            key = "custody" if t.asset_id else "other"
            by_year[t.date.year][key] += float(book.to_base(D(t.amount), t.currency, t.date) * share)
        elif t.type == "loan_payment" and t.fee:
            by_year[t.date.year]["loan_interest"] += float(book.to_base(D(t.fee), t.currency, t.date) * share)
        elif t.fee:
            by_year[t.date.year]["trading"] += float(book.to_base(D(t.fee), t.currency, t.date) * share)
    h = book.holdings()
    ter_rows = []
    for r in h["assets"]:
        if r["ter"] and r["value_base"] > 0:
            cost = D(r["value_base"]) * D(r["ter"]) / HUNDRED
            ter_rows.append({"name": r["name"], "ter": r["ter"], "value": r["value_base"], "annual_cost": cost})
    total_value = sum((D(r["value_base"]) for r in h["assets"] if not r["is_liability"]), ZERO)
    ter_total = sum((r["annual_cost"] for r in ter_rows), ZERO)
    return {"by_year": [{"year": y, **v, "total": sum(v.values())} for y, v in sorted(by_year.items())],
            "ter": sorted(ter_rows, key=lambda r: -r["annual_cost"]), "ter_annual_total": ter_total,
            "weighted_ter_pct": (ter_total / total_value * HUNDRED) if total_value else ZERO}


_FUND_CACHE: dict[str, tuple[float, dict]] = {}


def _fund_data(symbol: str) -> dict:
    cached = _FUND_CACHE.get(symbol)
    if cached and time.time() - cached[0] < 86400:
        return cached[1]
    data = {"holdings": {}, "sectors": {}}
    if Config.OFFLINE:
        return data
    try:
        import yfinance as yf
        fd = yf.Ticker(symbol).funds_data
        th = fd.top_holdings
        if th is not None and not th.empty:
            for sym, row in th.iterrows():
                data["holdings"][str(sym)] = {"name": str(row.get("Name", sym)), "weight": float(row.get("Holding Percent", 0))}
        sw = fd.sector_weightings or {}
        data["sectors"] = {k: float(v) for k, v in sw.items()}
    except Exception as exc:
        log.debug("funds_data %s: %s", symbol, exc)
    _FUND_CACHE[symbol] = (time.time(), data)
    return data


SECTOR_LABELS = {"realestate": "Inmobiliario", "consumer_cyclical": "Consumo cíclico", "basic_materials": "Materiales",
                 "consumer_defensive": "Consumo defensivo", "technology": "Tecnología",
                 "communication_services": "Comunicaciones", "financial_services": "Financiero",
                 "utilities": "Utilities", "industrials": "Industria", "energy": "Energía", "healthcare": "Salud"}
YAHOO_SECTOR_TO_KEY = {"Real Estate": "realestate", "Consumer Cyclical": "consumer_cyclical",
                       "Basic Materials": "basic_materials", "Consumer Defensive": "consumer_defensive",
                       "Technology": "technology", "Communication Services": "communication_services",
                       "Financial Services": "financial_services", "Utilities": "utilities",
                       "Industrials": "industrials", "Energy": "energy", "Healthcare": "healthcare"}


def lookthrough(book: Book) -> dict:
    """Aggregate real exposure to companies and sectors through ETFs/funds (top holdings only)."""
    h = book.holdings()
    equity = [r for r in h["assets"] if r["asset_class"] == "equity" and r["value_base"] > 0]
    total = sum((D(r["value_base"]) for r in equity), ZERO)
    companies: dict[str, dict] = defaultdict(lambda: {"name": "", "value": 0.0, "via": set()})
    sectors: dict[str, float] = defaultdict(float)
    covered_companies = 0.0
    covered_sectors = 0.0
    for r in equity:
        v = float(r["value_base"])
        if r["kind"] == "stock":
            key = r["symbol"] or r["name"]
            companies[key]["name"] = r["name"]
            companies[key]["value"] += v
            companies[key]["via"].add("directo")
            covered_companies += v
            sk = YAHOO_SECTOR_TO_KEY.get(r["sector"] or "", None)
            if sk:
                sectors[sk] += v
                covered_sectors += v
            continue
        if not r["symbol"]:
            continue
        fd = _fund_data(r["symbol"])
        hsum = 0.0
        for sym, info in fd["holdings"].items():
            companies[sym]["name"] = info["name"]
            companies[sym]["value"] += v * info["weight"]
            companies[sym]["via"].add(r["name"])
            hsum += info["weight"]
        covered_companies += v * hsum
        ssum = sum(fd["sectors"].values())
        for k, w in fd["sectors"].items():
            sectors[k] += v * w
        covered_sectors += v * min(1.0, ssum)
    t = float(total) or 1.0
    top = sorted(({"symbol": k, "name": c["name"], "value": c["value"], "weight_pct": c["value"] / t * 100,
                   "via": sorted(c["via"])} for k, c in companies.items()), key=lambda x: -x["value"])[:40]
    return {"equity_total": float(total), "companies": top,
            "sectors": sorted(({"key": k, "label": SECTOR_LABELS.get(k, k), "value": v, "weight_pct": v / t * 100}
                               for k, v in sectors.items()), key=lambda x: -x["value"]),
            "coverage": {"companies_pct": covered_companies / t * 100, "sectors_pct": covered_sectors / t * 100},
            "note": "Los datos gratuitos solo incluyen las principales posiciones (top 10) de cada fondo; la "
                    "cobertura indica qué parte de tu renta variable está desglosada."}

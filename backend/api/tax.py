"""Tax API (D1–D6): IRPF estimate, Renta summary, 720/721, Patrimonio, checklist, carryforwards,
CSV export, sale simulator and tax-loss harvesting candidates. ESTIMATES ONLY."""

from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal

from flask import Blueprint, Response, g, request
from sqlalchemy import select

from api.common import ApiError, body, err, ok, owned, parse_dec, to_dict
from db import SessionLocal
from domain.money import D, ZERO
from models import Asset, Filing720, TaxCarryforward, User
from services import fx as fxs
from services import tax_service as ts
from tax.engine import TaxEvent, available_years, compute_lots, rules_for

bp = Blueprint("tax", __name__, url_prefix="/api/tax")
DISCLAIMER = ("Estimación orientativa para preparar la declaración y llevar el registro. No sustituye a Renta Web "
              "ni al asesoramiento profesional. Verifica los parámetros con el BOE/AEAT.")


def _taxpayer() -> User:
    uid = request.args.get("user_id") or (request.get_json(silent=True) or {}).get("user_id")
    if not uid or int(uid) == g.user.id:
        return g.user
    u = SessionLocal.get(User, int(uid))
    if not u or u.household_id != g.household_id:
        raise ApiError("Contribuyente no encontrado", 404)
    if g.user.role != "owner":
        raise ApiError("Solo un titular (owner) puede ver la fiscalidad de otros miembros", 403)
    return u


def _year() -> int:
    return int(request.args.get("year") or (request.get_json(silent=True) or {}).get("year") or date.today().year - 1)


@bp.get("/years")
def years():
    u = _taxpayer()
    events = ts.build_events(u)
    active = sorted({e.date.year for e in events})
    return ok({"rules_years": available_years(), "active_years": active, "current": date.today().year,
               "disclaimer": DISCLAIMER})


@bp.get("/report")
def report():
    u, y = _taxpayer(), _year()
    r = ts.year_report(u, y)
    r["disclaimer"] = DISCLAIMER
    return ok(r)


@bp.get("/renta")
def renta():
    u, y = _taxpayer(), _year()
    r = ts.renta_summary(u, y)
    r["disclaimer"] = DISCLAIMER
    return ok(r)


@bp.get("/models")
def models():
    u, y = _taxpayer(), _year()
    return ok({**ts.models_720_721(u, y), "disclaimer": DISCLAIMER})


@bp.get("/wealth")
def wealth():
    u, y = _taxpayer(), _year()
    return ok({**ts.wealth(u, y), "disclaimer": DISCLAIMER})


@bp.get("/rules")
def rules():
    return ok(rules_for(_year()))


@bp.get("/checklist")
def checklist():
    u, y = _taxpayer(), _year()
    items = ts.checklist(u, y)
    SessionLocal.commit()
    done = sum(1 for i in items if i["done"])
    return ok({"year": y, "items": items, "done": done, "total": len(items)})


@bp.put("/checklist")
def update_checklist():
    u, y = _taxpayer(), _year()
    data = body()
    p = ts.profile(u, y)
    cl = dict(p.checklist or {})
    key = data.get("key")
    if not key:
        return err("Falta 'key'")
    cl[key] = {"done": bool(data.get("done")), "notes": data.get("notes")}
    p.checklist = cl
    SessionLocal.commit()
    return ok(cl[key])


@bp.get("/profile")
def get_profile():
    u, y = _taxpayer(), _year()
    p = ts.profile(u, y)
    SessionLocal.commit()
    return ok({"year": y, "data": p.data or {}})


@bp.put("/profile")
def put_profile():
    u, y = _taxpayer(), _year()
    data = body().get("data") or {}
    allowed = {"marginal_rate_general", "company_pension_contribution", "rent_contracts_new", "work_income",
               "work_withholdings", "patrimonio_bonus_pct", "patrimonio_exempt_minimum", "notes", "joint_filing",
               "region"}
    p = ts.profile(u, y)
    p.data = {**(p.data or {}), **{k: v for k, v in data.items() if k in allowed}}
    SessionLocal.commit()
    return ok({"year": y, "data": p.data})


# ── carryforwards ────────────────────────────────────────────────────────────

@bp.get("/carryforwards")
def list_cf():
    return ok(ts.carryforwards(_taxpayer()))


@bp.post("/carryforwards")
def add_cf():
    u = _taxpayer()
    data = body()
    if data.get("kind") not in ("gp", "rcm"):
        return err("kind debe ser 'gp' o 'rcm'")
    c = TaxCarryforward(user_id=u.id, origin_year=int(data["origin_year"]), kind=data["kind"],
                        amount=parse_dec(data.get("amount"), "amount", True, True), notes=data.get("notes"))
    SessionLocal.add(c)
    SessionLocal.commit()
    return ok(to_dict(c), 201)


@bp.delete("/carryforwards/<int:cf_id>")
def del_cf(cf_id: int):
    c = SessionLocal.get(TaxCarryforward, cf_id)
    if not c or c.user_id not in {m.id for m in g.user.household.users}:
        raise ApiError("No encontrado", 404)
    SessionLocal.delete(c)
    SessionLocal.commit()
    return ok({"deleted": cf_id})


# ── 720 filings ──────────────────────────────────────────────────────────────

@bp.get("/filings")
def list_filings():
    u = _taxpayer()
    rows = SessionLocal.execute(select(Filing720).where(Filing720.user_id == u.id).order_by(Filing720.year)).scalars()
    return ok([to_dict(r) for r in rows])


@bp.post("/filings")
def add_filing():
    u = _taxpayer()
    data = body()
    if data.get("model") not in ("720", "721") or data.get("category") not in ("accounts", "securities",
                                                                               "real_estate", "crypto"):
        return err("Modelo o categoría no válidos")
    f = SessionLocal.execute(select(Filing720).where(Filing720.user_id == u.id, Filing720.model == data["model"],
                                                     Filing720.year == int(data["year"]),
                                                     Filing720.category == data["category"])).scalar()
    f = f or Filing720(user_id=u.id, model=data["model"], year=int(data["year"]), category=data["category"])
    f.declared_value = parse_dec(data.get("declared_value"), "declared_value", True, True)
    SessionLocal.add(f)
    SessionLocal.commit()
    return ok(to_dict(f), 201)


@bp.delete("/filings/<int:fid>")
def del_filing(fid: int):
    f = SessionLocal.get(Filing720, fid)
    if not f or f.user_id not in {m.id for m in g.user.household.users}:
        raise ApiError("No encontrado", 404)
    SessionLocal.delete(f)
    SessionLocal.commit()
    return ok({"deleted": fid})


# ── export ───────────────────────────────────────────────────────────────────

@bp.get("/export.csv")
def export_csv():
    u, y = _taxpayer(), _year()
    r = ts.year_report(u, y)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([f"InvestDashboard — Informe fiscal {y} — {u.display_name}", "", DISCLAIMER])
    w.writerow([])
    w.writerow(["TRANSMISIONES (FIFO)", "Fecha", "Valor", "Clave", "Categoría", "Cantidad", "Valor transmisión €",
                "Valor adquisición €", "Ganancia/pérdida €", "Pérdida diferida €", "Pérdida liberada €",
                "Computable €", "Fechas de adquisición", "Cuenta", "Nota"])
    for d in r["disposals"]:
        w.writerow(["", d.date.isoformat(), d.name, d.key, d.category, f"{d.qty:.6f}", f"{d.proceeds_eur:.2f}",
                    f"{d.cost_eur:.2f}", f"{d.gain_eur:.2f}", f"{d.deferred_loss:.2f}", f"{d.released_loss:.2f}",
                    f"{d.computable_gain:.2f}", " | ".join(c[3].isoformat() for c in d.consumed),
                    d.account_name, d.note])
    w.writerow([])
    w.writerow(["RENDIMIENTOS", "Fecha", "Tipo", "Origen", "Bruto €", "Retención España €",
                "Retención extranjero €", "Gastos €", "País", "Cuenta"])
    for i in r["income_rows"]:
        w.writerow(["", i["date"].isoformat(), i["type"], i["name"], f"{i['gross']:.2f}", f"{i['withheld_es']:.2f}",
                    f"{i['withheld_foreign']:.2f}", f"{i['fee']:.2f}", i.get("country") or "", i.get("account") or ""])
    w.writerow([])
    w.writerow(["RESUMEN"])
    for k, v in (("RCM neto", r["rcm"]["net"]), ("Ganancias/pérdidas netas", r["gp"]["net"]),
                 ("Base liquidable del ahorro", r["base_ahorro"]), ("Cuota estimada", r["cuota_ahorro"]),
                 ("Deducción doble imposición", r["double_taxation"]["deduction"]),
                 ("Retenciones", r["withholdings"]), ("Resultado estimado (parte ahorro)", r["result_estimate"])):
        w.writerow(["", k, f"{v:.2f}"])
    out = "\ufeff" + buf.getvalue()
    return Response(out, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="fiscal_{y}_{u.id}.csv"'})


# ── simulators ───────────────────────────────────────────────────────────────

@bp.get("/simulate-sale")
def simulate_sale():
    """What-if: sell `quantity` of an asset at `price` today → FIFO gain and estimated tax."""
    u = _taxpayer()
    a = owned(Asset, request.args.get("asset_id"))
    qty = parse_dec(request.args.get("quantity"), "quantity", True, True)
    price = parse_dec(request.args.get("price"), "price", True, True)
    ccy = request.args.get("currency") or a.currency
    events = ts.build_events(u)
    fake = TaxEvent(id=10**9, date=date.today(), type="sell", key=a.tax_key, kind=a.kind, name=a.name,
                    quantity=qty, amount=qty * price, currency=ccy, listed=a.listed)
    lr = compute_lots(events + [fake], fxs.eur_per)
    d = next((x for x in lr.disposals if x.event_id == fake.id), None)
    if d is None:
        return err("No se pudo simular")
    rules = rules_for(date.today().year)
    marginal_rate = D(rules["savings_brackets"][0][1])
    current = ts.year_report(u, date.today().year)
    from tax.engine import apply_scale
    base_now = current["base_ahorro"]
    base_after = base_now + d.computable_gain
    delta_tax = apply_scale(max(ZERO, base_after), rules["savings_brackets"]) - apply_scale(max(ZERO, base_now), rules["savings_brackets"])
    return ok({"gain": d.gain_eur, "computable": d.computable_gain, "cost": d.cost_eur, "proceeds": d.proceeds_eur,
               "lots": [{"acq_date": c[3], "qty": c[1], "cost": c[2]} for c in d.consumed],
               "estimated_tax_delta": delta_tax, "first_bracket_rate": marginal_rate, "note": d.note,
               "warnings": lr.warnings, "disclaimer": DISCLAIMER})


@bp.get("/harvest")
def harvest():
    """Tax-loss harvesting candidates: open lots with unrealised losses, and the realised gains to offset."""
    from services.valuation import Book
    u = _taxpayer()
    y = date.today().year
    book = Book(SessionLocal, g.household_id, base="EUR", user_id=u.id)
    h = book.holdings()
    cands = []
    for r in h["assets"]:
        if r["unrealized_base"] < 0 and not r["is_liability"] and r["kind"] in (
                "stock", "etf", "fund", "crypto", "commodity", "bond_fund", "money_market_fund"):
            a = book.assets[r["asset_id"]]
            months = rules_for(y)["antiaplicacion_months_listed" if a.listed else "antiaplicacion_months_unlisted"]
            cands.append({"asset_id": r["asset_id"], "name": r["name"], "kind": r["kind"],
                          "unrealized": r["unrealized_base"], "value": r["value_base"],
                          "wash_sale_window_months": 0 if r["kind"] == "crypto" else months,
                          "fund_transfer_alternative": a.transfer_eligible})
    rep = ts.year_report(u, y)
    return ok({"year": y, "realized_gains_ytd": rep["gp"]["gains"], "realized_losses_ytd": rep["gp"]["losses"],
               "rcm_ytd": rep["rcm"]["net"], "candidates": sorted(cands, key=lambda c: c["unrealized"]),
               "note": "Vender con pérdidas y recomprar el mismo valor dentro de la ventana difiere la pérdida "
                       "(regla antiaplicación). Los fondos traspasables pueden cambiarse sin tributar.",
               "disclaimer": DISCLAIMER})

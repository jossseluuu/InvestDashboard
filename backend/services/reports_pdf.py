"""PDF reports (I9): wealth report for a period and the annual tax dossier. Built with reportlab."""

from __future__ import annotations

import io
from xml.sax.saxutils import escape
from datetime import date, timedelta
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from db import SessionLocal
from domain.money import ZERO
from models import User
from services import budget as bud
from services import insights
from services import performance as perf
from services import tax_service as ts
from services.valuation import Book

ACCENT = colors.HexColor("#1f4e79")
STRIPE = colors.HexColor("#f2f5f9")
DISCLAIMER = ("Documento generado automáticamente por InvestDashboard a partir de los datos registrados. Las cifras "
              "fiscales son estimaciones orientativas que no sustituyen a Renta Web ni al asesoramiento profesional.")

CLASS_ES = {"cash": "Liquidez", "equity": "Renta variable", "fixed_income": "Renta fija", "fund": "Fondos",
            "real_estate": "Inmuebles", "crypto": "Cripto", "commodity": "Materias primas", "pension": "Pensiones",
            "insurance": "Seguros", "alternative": "Alternativos", "liability": "Deudas", "other": "Otros"}


GLYPHS = {"≤": "<=", "≥": ">=", "≠": "distinto de", "✔": "", "✓": "", "→": "->", "←": "<-", "≈": "~", "Δ": "Var."}


def safe(text) -> str:
    """Plain text for the standard PDF fonts (WinAnsi): map unsupported symbols, drop the rest."""
    s = str(text)
    for k, v in GLYPHS.items():
        s = s.replace(k, v)
    return s.encode("cp1252", errors="replace").decode("cp1252").replace("\ufffd", "?")


def esc(text) -> str:
    """Safe text escaped for reportlab's Paragraph mini-markup."""
    return escape(safe(text))


def eur(v, ccy: str = "€") -> str:
    if v is None:
        return "—"
    s = f"{Decimal(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{s} {ccy}"


def pct(v) -> str:
    return "—" if v is None else f"{float(v):+.2f} %".replace(".", ",")


class _Doc:
    def __init__(self, title: str, subtitle: str):
        self.buf = io.BytesIO()
        self.title = title
        self.subtitle = subtitle
        ss = getSampleStyleSheet()
        self.h1 = ParagraphStyle("h1", parent=ss["Heading1"], textColor=ACCENT, fontSize=17, spaceAfter=4)
        self.h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=ACCENT, fontSize=12.5, spaceBefore=10)
        self.p = ParagraphStyle("p", parent=ss["BodyText"], fontSize=9, leading=12)
        self.cell = ParagraphStyle("cell", parent=self.p, fontSize=8, leading=10)
        self.small = ParagraphStyle("s", parent=self.p, fontSize=7.5, textColor=colors.grey, leading=9.5)
        self.story: list = [Paragraph(esc(title), self.h1), Paragraph(esc(subtitle), self.small), Spacer(1, 6)]

    def h(self, text: str):
        self.story.append(Paragraph(esc(text), self.h2))

    def para(self, text: str, small: bool = False, markup: bool = False):
        """markup=True only for trusted text whose dynamic parts were already passed through esc()."""
        self.story.append(Paragraph(text if markup else esc(text), self.small if small else self.p))

    def table(self, header: list[str], rows: list[list], widths: list[float] | None = None, num_cols: set[int] | None = None):
        if not rows:
            self.para("<i>Sin datos.</i>", markup=True)
            return
        num_cols = num_cols if num_cols is not None else set(range(1, len(header)))
        def cell(c):
            if not isinstance(c, str):
                return c
            return Paragraph(esc(c), self.cell) if len(c) > 40 else safe(c)
        data = [[safe(h) for h in header]] + [[cell(c) for c in r] for r in rows]
        t = Table(data, colWidths=[w * mm for w in widths] if widths else None, repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), ACCENT), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                 ("FONTSIZE", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                 ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.lightgrey),
                 ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
        for c in num_cols:
            style.append(("ALIGN", (c, 0), (c, -1), "RIGHT"))
        for i in range(2, len(data), 2):
            style.append(("BACKGROUND", (0, i), (-1, i), STRIPE))
        t.setStyle(TableStyle(style))
        self.story.append(t)

    def kv(self, pairs: list[tuple[str, str]]):
        self.table(["Concepto", "Importe"], [[k, v] for k, v in pairs], widths=[110, 60])

    def build(self) -> bytes:
        def footer(canvas, doc):
            canvas.saveState()
            canvas.setFont("Helvetica", 7)
            canvas.setFillColor(colors.grey)
            canvas.drawString(15 * mm, 10 * mm, f"{self.title} · generado {date.today().strftime('%d/%m/%Y')}")
            canvas.drawRightString(195 * mm, 10 * mm, f"Página {doc.page}")
            canvas.restoreState()
        self.story += [Spacer(1, 10), Paragraph(esc(DISCLAIMER), self.small)]
        SimpleDocTemplate(self.buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                          bottomMargin=18 * mm, title=self.title).build(self.story, onFirstPage=footer,
                                                                        onLaterPages=footer)
        return self.buf.getvalue()


def wealth_report(household_id: int, start: date, end: date, user_id: int | None = None,
                  base: str | None = None) -> bytes:
    """Period report (monthly/annual): net worth, allocation, holdings, performance, income, cash flow."""
    book = Book(SessionLocal, household_id, base=base, user_id=user_id)
    s_end = book.summary(end, live=False if end < date.today() else None)
    s_start = book.summary(start, live=False)
    ccy = "€" if book.base == "EUR" else book.base
    d = _Doc("Informe patrimonial", f"Periodo {(start + timedelta(days=1)).strftime('%d/%m/%Y')} – {end.strftime('%d/%m/%Y')} · "
                                    f"moneda {book.base}")
    d.h("Resumen")
    flows = sum((a for dt, a in book.ledger_at(end).flows if start < dt <= end), ZERO)
    change = s_end["net_worth"] - s_start["net_worth"]
    d.kv([("Patrimonio neto al inicio", eur(s_start["net_worth"], ccy)),
          ("Patrimonio neto al final", eur(s_end["net_worth"], ccy)),
          ("Variación total", eur(change, ccy)),
          ("  · de la que aportaciones netas", eur(flows, ccy)),
          ("  · de la que rendimiento (mercado, intereses…)", eur(change - flows, ccy)),
          ("Activos", eur(s_end["assets_total"], ccy)), ("Deudas", eur(s_end["liabilities_total"], ccy)),
          ("Liquidez", eur(s_end["cash_total"], ccy)),
          ("Plusvalías latentes", eur(s_end["unrealized"], ccy))])
    if s_end["stale_assets"]:
        d.para(f"<b>Atención:</b> valores sin precio actualizado: {esc(', '.join(s_end['stale_assets'][:15]))}.",
               small=True, markup=True)

    d.h("Distribución por clase de activo")
    total = sum(s_end["breakdowns"]["asset_class"].values(), ZERO) or Decimal(1)
    d.table(["Clase", "Valor", "%"], [[CLASS_ES.get(k, k), eur(v, ccy), f"{v / total * 100:.1f} %".replace(".", ",")]
                                      for k, v in sorted(s_end["breakdowns"]["asset_class"].items(), key=lambda x: -x[1])],
            widths=[80, 50, 30])
    d.h("Por entidad")
    d.table(["Entidad", "Valor"], [[k, eur(v, ccy)] for k, v in
                                   sorted(s_end["breakdowns"]["institution"].items(), key=lambda x: -x[1])],
            widths=[110, 60])

    d.h("Posiciones")
    rows = [[r["name"][:38], r["account_name"][:22], eur(r["value_base"], ccy), (eur(r["unrealized_base"], ccy) if r.get("cost_known") else "—"),
             f"{float(r['unrealized_pct']):+.1f} %".replace(".", ",") if r.get("unrealized_pct") is not None else "—"]
            for r in sorted(s_end["holdings"], key=lambda r: -abs(r["value_base"])) if not r["closed"]]
    d.table(["Activo", "Cuenta", "Valor", "Latente", "%"], rows, widths=[62, 42, 30, 28, 18], num_cols={2, 3, 4})
    d.h("Cuentas de efectivo")
    d.table(["Cuenta", "Divisa", "Saldo"], [[c["account_name"], c["currency"], eur(c["value_base"], ccy)]
                                            for c in s_end["cash"] if c["value_base"]], widths=[100, 25, 45], num_cols={2})

    po = perf.overview(household_id) if user_id is None else {"empty": True}
    if not po.get("empty"):
        d.h("Rentabilidad")
        p = po["periods"]
        d.kv([(f"TWR {k}", pct((p.get(k) or {}).get("return_pct"))) for k in ("1M", "3M", "YTD", "1Y", "3Y", "MAX") if k in p] +
             [("TIR (money-weighted)", pct(po.get("xirr_pct"))),
              ("Volatilidad anualizada", pct(po["risk"].get("volatility_pct"))),
              ("Máxima caída", pct(po["risk"].get("max_drawdown_pct")))])

    first_day = start + timedelta(days=1)   # `start` is the closing date of the previous period
    inc = insights.passive_income(book)
    in_period = [m for m in inc["months"] if first_day.strftime("%Y-%m") <= m["month"] <= end.strftime("%Y-%m")]
    d.h("Ingresos pasivos del periodo")
    d.table(["Mes", "Dividendos", "Intereses", "Cupones", "Alquileres", "Neto"],
            [[m["month"], eur(m.get("dividend", 0), ccy), eur(m.get("interest", 0), ccy), eur(m.get("coupon", 0), ccy),
              eur(m.get("rent", 0), ccy), eur(m.get("net", 0), ccy)] for m in in_period], widths=[22, 30, 30, 30, 30, 30])

    cf = bud.cashflow(household_id, first_day, end, book.base)
    d.h("Flujo de caja (ingresos y gastos)")
    d.kv([("Ingresos", eur(cf["total_income"], ccy)), ("Gastos", eur(cf["total_expense"], ccy)),
          ("Tasa de ahorro", pct(cf["savings_rate_pct"]).replace("+", ""))])
    top = sorted(cf["by_category"].items(), key=lambda x: -abs(x[1]))[:12]
    d.table(["Categoría", "Importe"], [[k, eur(v, ccy)] for k, v in top], widths=[110, 60])
    return d.build()


def tax_report(user: User, year: int) -> bytes:
    """Annual tax dossier for one taxpayer: renta (savings base), 720/721, Patrimonio, documents checklist."""
    r = ts.year_report(user, year)
    d = _Doc(f"Dossier fiscal {year}", f"Contribuyente: {user.display_name} · residencia {user.tax_residence or 'ES'} "
                                       f"· parámetros {'verificados' if r['rules']['verified'] else 'PENDIENTES DE VERIFICAR'}")
    d.h("1. IRPF — base del ahorro (estimación)")
    d.kv([("Dividendos", eur(r["rcm"]["dividends"])), ("Intereses", eur(r["rcm"]["interest"])),
          ("Transmisión de activos financieros (RCM)", eur(r["rcm"]["transmission"])),
          ("Gastos deducibles", eur(r["rcm"]["deductible_expenses"])), ("RCM neto", eur(r["rcm"]["net"])),
          ("Ganancias patrimoniales", eur(r["gp"]["gains"])), ("Pérdidas patrimoniales", eur(r["gp"]["losses"])),
          ("Pérdidas diferidas (antiaplicación) este año", eur(r["gp"]["deferred_this_year"])),
          ("Pérdidas liberadas este año", eur(r["gp"]["released_this_year"])),
          ("Ganancias/pérdidas netas", eur(r["gp"]["net"])), ("Base liquidable del ahorro", eur(r["base_ahorro"])),
          ("Cuota íntegra del ahorro", eur(r["cuota_ahorro"])),
          ("Deducción por doble imposición internacional", eur(r["double_taxation"]["deduction"])),
          ("Retenciones practicadas en España", eur(r["withholdings"])),
          ("Resultado estimado (solo parte del ahorro)", eur(r["result_estimate"]))])
    if r["compensation"]:
        d.para("<b>Compensación (art. 49 LIRPF):</b> " + esc(
               "; ".join(f"{k}: {eur(v) if isinstance(v, Decimal) else v}" for k, v in r["compensation"].items()
                         if not isinstance(v, (list, dict)))), small=True, markup=True)
    d.h("Casillas orientativas de Renta Web")
    cas = r.get("casillas") or {}
    if cas.get("_comment"):
        d.para(cas["_comment"], small=True)
    d.table(["Apartado de Renta Web", "Casilla"],
            [[(v or {}).get("apartado") or k, (v or {}).get("casilla") or "—"] for k, v in cas.items()
             if not k.startswith("_") and isinstance(v, dict)], widths=[150, 25], num_cols=set())

    d.h("2. Transmisiones (FIFO)")
    d.table(["Fecha", "Valor", "Cant.", "Transmisión", "Adquisición", "Computable"],
            [[x.date.strftime("%d/%m/%Y"), x.name[:34], f"{x.qty:.4f}", eur(x.proceeds_eur), eur(x.cost_eur),
              eur(x.computable_gain)] for x in r["disposals"]], widths=[20, 55, 20, 28, 28, 28], num_cols={2, 3, 4, 5})
    d.h("3. Rendimientos cobrados")
    d.table(["Fecha", "Tipo", "Origen", "Bruto", "Ret. ES", "Ret. ext."],
            [[i["date"].strftime("%d/%m/%Y"), i["type"], i["name"][:34], eur(i["gross"]), eur(i["withheld_es"]),
              eur(i["withheld_foreign"])] for i in r["income_rows"]], widths=[20, 22, 60, 25, 22, 22], num_cols={3, 4, 5})
    if r["double_taxation"]["rows"]:
        d.h("Doble imposición internacional")
        d.table(["País", "Bruto", "Ret. ext.", "Límite convenio", "Recuperable en origen"],
                [[x["country"], eur(x["gross"]), eur(x["withheld_foreign"]), eur(x["treaty_cap"]),
                  eur(x["recoverable_abroad"])] for x in r["double_taxation"]["rows"]], widths=[20, 35, 35, 35, 40])
    gb = r["general_base_items"]
    if any(gb.get(k) for k in ("rent_gross", "pension_contributions", "pension_benefits")):
        d.h("Partidas de la base general")
        d.kv([("Alquileres íntegros", eur(gb["rent_gross"])), ("Gastos de alquiler", eur(gb["rent_expenses"])),
              ("Rendimiento neto reducido", eur(gb["rent_taxable"])),
              ("Aportaciones a planes de pensiones", eur(gb["pension_contributions"])),
              ("Reducción aplicable (límite)", eur(gb["pension_reduction"])),
              ("Prestaciones de planes (rend. trabajo)", eur(gb["pension_benefits"]))])
    if r["warnings"]:
        d.h("Avisos")
        for w in r["warnings"]:
            d.para(f"• {w}", small=True)

    d.story.append(PageBreak())
    m = ts.models_720_721(user, year)
    d.h(f"4. Modelos informativos 720 / 721 (plazo hasta 31/03/{year + 1})")
    for model in ("720", "721"):
        rows = (m.get(model) or {}).get("rows", [])
        d.table([f"Modelo {model}: bloque", "Valor", "¿Obligado?", "Motivo"],
                [[x["category"], eur(x["total"]), "SÍ" if x["must_file"] else "No", x["reason"]] for x in rows],
                widths=[30, 30, 20, 100], num_cols={1})
    for n in m.get("notes", []):
        d.para(f"• {n}", small=True)

    w = ts.wealth(user, year)
    d.h("5. Impuesto sobre el Patrimonio y de Solidaridad (escala estatal)")
    d.kv([("Patrimonio bruto", eur(w["gross_assets"])), ("Exención vivienda habitual", eur(w["habitual_home_exempt"])),
          ("Otros bienes exentos", eur(w["exempt_assets"])), ("Deudas", eur(w["debts"])),
          ("Base imponible", eur(w["base_imponible"])), ("Mínimo exento", eur(w["exempt_minimum"])),
          ("Base liquidable", eur(w["base_liquidable"])), ("Cuota IP estimada", eur(w["cuota_ip"])),
          ("Cuota Solidaridad estimada", eur(w["cuota_solidaridad"])),
          ("¿Obligado a presentar el 714?", "SÍ" if w["must_file_714"] else "No")])
    d.para(w["note"] + " " + w["valuation_note"], small=True)

    d.h("6. Checklist documental")
    items = ts.checklist(user, year)
    d.table(["Documento", "Estado", "Adjuntos"],
            [[i["title"], "listo" if i["done"] else "pendiente", ", ".join(x["title"] for x in i["documents"]) or "—"]
             for i in items], widths=[100, 25, 55], num_cols=set())
    d.h("Fuentes de los parámetros")
    for s in r["rules"]["sources"]:
        d.para(f"• {s}", small=True)
    return d.build()

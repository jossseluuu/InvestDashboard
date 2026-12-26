"""PDF reports API (I9)."""

from __future__ import annotations

from datetime import date, timedelta

from flask import Blueprint, Response, g, request

from api.common import ApiError, parse_date
from api.tax import _taxpayer, _year
from services import reports_pdf

bp = Blueprint("reports", __name__, url_prefix="/api/reports")


def _pdf(data: bytes, name: str) -> Response:
    return Response(data, mimetype="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@bp.get("/wealth.pdf")
def wealth_pdf():
    """?period=month|year|custom&month=YYYY-MM&year=YYYY&start=&end=&view=household|me"""
    period = request.args.get("period", "month")
    today = date.today()
    if period == "month":
        m = request.args.get("month") or (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        y, mo = map(int, m.split("-"))
        start = date(y, mo, 1)
        end = (date(y + (mo == 12), mo % 12 + 1, 1)) - timedelta(days=1)
    elif period == "year":
        y = int(request.args.get("year") or today.year - 1)
        start, end = date(y, 1, 1), date(y, 12, 31)
    else:
        start, end = parse_date(request.args.get("start"), "start"), parse_date(request.args.get("end"), "end")
    end = min(end, today)
    if start >= end:
        raise ApiError("Periodo no válido")
    user_id = g.user.id if request.args.get("view") == "me" else None
    data = reports_pdf.wealth_report(g.household_id, start - timedelta(days=1), end, user_id,
                                     request.args.get("currency"))
    return _pdf(data, f"informe_{start.isoformat()}_{end.isoformat()}.pdf")


@bp.get("/tax.pdf")
def tax_pdf():
    u, y = _taxpayer(), _year()
    return _pdf(reports_pdf.tax_report(u, y), f"dossier_fiscal_{y}_{u.id}.pdf")

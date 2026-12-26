"""Market API: search, quotes, history, FX, fundamentals, news (K2), macro and rate comparator (K3)."""

from __future__ import annotations

from datetime import date, timedelta

from flask import Blueprint, g, request
from sqlalchemy import select

from api.common import body, err, ok, owned, parse_date, parse_dec, to_dict
from db import SessionLocal
from domain import fixed_income as fi
from domain.money import D, ZERO
from models import MarketOffer
from services import fx, macro, prices
from services.valuation import Book

bp = Blueprint("market", __name__, url_prefix="/api/market")


@bp.get("/search")
def search():
    q = request.args.get("q", "")
    return ok(prices.search(q, int(request.args.get("limit", 10))))


@bp.get("/quote")
def quote():
    sym = request.args.get("symbol")
    if not sym:
        return err("Falta symbol")
    q = prices.get_quote(sym, request.args.get("source", "yfinance"))
    meta = prices.metadata(sym) if request.args.get("meta") == "1" else None
    return ok({"quote": q, "meta": meta})


@bp.get("/history")
def history():
    sym = request.args.get("symbol")
    if not sym:
        return err("Falta symbol")
    start = parse_date(request.args.get("from"), "from", False) or date.today() - timedelta(days=365)
    prices.ensure_history(sym, start, date.today(), request.args.get("source", "yfinance"))
    return ok([{"date": d, "close": c} for d, c in prices.history_series(sym, start)])


@bp.get("/fx")
def fx_rates():
    base = (request.args.get("base") or g.user.household.base_currency).upper()
    return ok({"base": base, "rates": fx.rates_table(base), "status": fx.status()})


@bp.post("/fx/sync")
def fx_sync():
    return ok({"rows": fx.sync_ecb(full=request.args.get("full") == "1")})


@bp.get("/fundamentals/<path:ticker>")
def fundamentals(ticker: str):
    from services.alpha_vantage_service import get_fundamentals
    return ok(get_fundamentals(ticker))


@bp.get("/dividends/<path:ticker>")
def dividends(ticker: str):
    from services.extras_service import get_dividends
    return ok(get_dividends(ticker))


@bp.get("/earnings/<path:ticker>")
def earnings(ticker: str):
    from services.extras_service import get_earnings_calendar
    return ok(get_earnings_calendar(ticker))


@bp.get("/recommendations/<path:ticker>")
def recommendations(ticker: str):
    from services.extras_service import get_analyst_recommendations
    return ok(get_analyst_recommendations(ticker))


@bp.get("/news")
def news():
    """General market news or news filtered by the household's directly-held stocks (K2)."""
    from services.finnhub_service import get_market_news, get_news
    scope = request.args.get("scope", "portfolio")
    days = int(request.args.get("days", 7))
    try:
        if scope == "general":
            return ok(get_market_news("general", days))
        if request.args.get("symbol"):
            return ok(get_news(request.args["symbol"], days))
        book = Book(SessionLocal, g.household_id)
        syms = sorted({a.symbol.split(".")[0] for a in book.assets.values()
                       if a.symbol and a.kind == "stock" and not a.archived})[:12]
        items = []
        for s in syms:
            for n in get_news(s, days)[:6]:
                items.append({**n, "ticker": s})
        items.sort(key=lambda n: n.get("datetime") or 0, reverse=True)
        return ok({"tickers": syms, "items": items[:80]})
    except Exception as exc:
        return err(f"Noticias no disponibles: {exc}", 502)


@bp.get("/macro")
def macro_latest():
    return ok({"inflation_yoy_pct": macro.inflation_yoy(),
               "series": [macro.latest(k) for k in macro.SERIES], "last_sync": macro.last_sync()})


@bp.post("/macro/sync")
def macro_sync():
    return ok(macro.sync_all())


# ── Comparator (K3) ──────────────────────────────────────────────────────────

@bp.get("/offers")
def offers():
    rows = SessionLocal.execute(select(MarketOffer).where(MarketOffer.household_id == g.household_id)
                                .order_by(MarketOffer.tae.desc())).scalars()
    return ok([to_dict(o) for o in rows])


@bp.post("/offers")
def add_offer():
    d = body()
    if not d.get("provider") or d.get("product_type") not in ("savings", "deposit", "bill", "mmf"):
        return err("Proveedor y tipo (savings/deposit/bill/mmf) obligatorios")
    o = MarketOffer(household_id=g.household_id, provider=d["provider"][:120], product_type=d["product_type"],
                    name=d.get("name"), tae=parse_dec(d.get("tae"), "tae", True, True),
                    term_months=int(d["term_months"]) if d.get("term_months") else None,
                    max_amount=parse_dec(d.get("max_amount"), "max_amount"), conditions=d.get("conditions"),
                    source_url=d.get("source_url"), as_of=parse_date(d.get("as_of") or date.today().isoformat()))
    SessionLocal.add(o)
    SessionLocal.commit()
    return ok(to_dict(o), 201)


@bp.delete("/offers/<int:oid>")
def del_offer(oid: int):
    SessionLocal.delete(owned(MarketOffer, oid))
    SessionLocal.commit()
    return ok({"deleted": oid})


@bp.get("/compare")
def compare():
    """Your cash & deposits vs. reference rates and your saved offers: yearly interest gained by switching."""
    book = Book(SessionLocal, g.household_id)
    s = book.summary()
    refs = {k: macro.latest(k) for k in ("ecb_dfr", "euribor_12m")}
    infl = macro.inflation_yoy()
    offers_ = list(SessionLocal.execute(select(MarketOffer).where(MarketOffer.household_id == g.household_id)).scalars())
    best_savings = max((o for o in offers_ if o.product_type == "savings"), key=lambda o: o.tae, default=None)
    rows = []
    for c in s["cash"]:
        if c["value_base"] <= 0:
            continue
        tae = D(c.get("tae") or 0)
        bal = D(c["value_base"])
        row = {"name": c["account_name"], "type": c["account_type"], "balance": bal, "tae": tae,
               "annual_interest": fi.savings_period_interest(bal, tae, 12),
               "real_rate_pct": (float(tae) - infl) if infl is not None else None}
        if best_savings:
            cap = D(best_savings.max_amount) if best_savings.max_amount else bal
            alt = fi.savings_period_interest(min(bal, cap), best_savings.tae, 12)
            row["best_offer"] = {"provider": best_savings.provider, "tae": best_savings.tae, "annual_interest": alt,
                                 "gain": alt - row["annual_interest"], "as_of": best_savings.as_of,
                                 "source_url": best_savings.source_url}
        rows.append(row)
    for r in s["holdings"]:
        if r["kind"] in ("deposit", "bill") and not r["closed"]:
            a = book.assets[r["asset_id"]]
            rows.append({"name": r["name"], "type": r["kind"], "balance": r["value_base"],
                         "tae": D((a.params or {}).get("tae") or 0) or None, "maturity_date": r["maturity_date"]})
    idle = sum((D(rw["balance"]) for rw in rows if rw["type"] == "checking" and not rw["tae"]), ZERO)
    return ok({"rows": rows, "references": refs, "inflation_yoy_pct": infl, "idle_cash": idle,
               "offers": [to_dict(o) for o in offers_],
               "note": "Las ofertas las introduces tú con su fuente y fecha; no se inventan tipos de mercado. "
                       "Las referencias proceden del BCE y Eurostat."})

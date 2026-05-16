"""Blueprint for /api/market — fundamentals, news, dividends, earnings, recommendations, currency."""

from flask import Blueprint, jsonify, request

market_bp = Blueprint("market", __name__)


def _ok(data):
    return jsonify({"ok": True, "data": data, "error": None})


def _err(message: str, status: int = 400):
    return jsonify({"ok": False, "data": None, "error": message}), status


@market_bp.get("/api/market/fundamentals/<ticker>")
def fundamentals(ticker: str):
    """Return fundamental data for a ticker via yFinance."""
    try:
        from services.alpha_vantage_service import get_fundamentals
        data = get_fundamentals(ticker.upper())
        return _ok(data)
    except ValueError as exc:
        return _err(str(exc), 404)
    except Exception as exc:
        return _err(str(exc), 500)


@market_bp.get("/api/market/news/general")
def market_news_general():
    """Return general market news (not ticker-specific)."""
    category = request.args.get("category", "general")
    try:
        from services.finnhub_service import get_market_news
        articles = get_market_news(category=category)
        return _ok(articles)
    except RuntimeError as exc:
        return _err(str(exc), 503)
    except Exception as exc:
        return _err(str(exc), 500)


@market_bp.get("/api/market/news/<ticker>")
def news(ticker: str):
    """Return recent company news for a ticker via Finnhub."""
    days = request.args.get("days", 7, type=int)
    try:
        from services.finnhub_service import get_news
        articles = get_news(ticker.upper(), days=days)
        return _ok(articles)
    except RuntimeError as exc:
        return _err(str(exc), 503)
    except ValueError as exc:
        return _err(str(exc), 404)
    except Exception as exc:
        return _err(str(exc), 500)


@market_bp.get("/api/market/overview")
def market_overview():
    """Return major indices snapshot via yFinance."""
    try:
        from services.alpha_vantage_service import get_market_overview
        data = get_market_overview()
        return _ok(data)
    except Exception as exc:
        return _err(str(exc), 500)


@market_bp.get("/api/market/dividends/<ticker>")
def dividends(ticker: str):
    """Return dividend history for a ticker."""
    try:
        from services.extras_service import get_dividends
        data = get_dividends(ticker.upper())
        return _ok(data)
    except ValueError as exc:
        return _err(str(exc), 404)
    except Exception as exc:
        return _err(str(exc), 500)


@market_bp.get("/api/market/earnings/<ticker>")
def earnings(ticker: str):
    """Return earnings calendar and EPS history for a ticker."""
    try:
        from services.extras_service import get_earnings_calendar
        data = get_earnings_calendar(ticker.upper())
        return _ok(data)
    except ValueError as exc:
        return _err(str(exc), 404)
    except Exception as exc:
        return _err(str(exc), 500)


@market_bp.get("/api/market/recommendations/<ticker>")
def recommendations(ticker: str):
    """Return analyst recommendations and price targets for a ticker."""
    try:
        from services.extras_service import get_analyst_recommendations
        data = get_analyst_recommendations(ticker.upper())
        return _ok(data)
    except ValueError as exc:
        return _err(str(exc), 404)
    except Exception as exc:
        return _err(str(exc), 500)


@market_bp.get("/api/market/currency")
def currency_rates():
    """
    Return exchange rates.
    Query params: base=USD (default), to=EUR (optional single conversion).
    """
    base = request.args.get("base", "USD").upper()
    to = request.args.get("to", "").upper()
    try:
        from services.currency_service import get_all_rates, get_rate
        if to:
            rate = get_rate(base, to)
            return _ok({"base": base, "to": to, "rate": rate})
        rates = get_all_rates(base)
        import logging
        logging.getLogger(__name__).info("Currency rates (base=%s): %s", base, rates)
        return _ok({"base": base, "rates": rates})
    except ValueError as exc:
        return _err(str(exc), 404)
    except Exception as exc:
        return _err(str(exc), 500)

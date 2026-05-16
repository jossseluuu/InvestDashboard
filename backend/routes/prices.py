"""Blueprint for /api/prices — current prices and historical OHLCV."""

from flask import Blueprint, jsonify, request
from services.market_service import get_history, get_prices
from models.asset import get_all_assets

prices_bp = Blueprint("prices", __name__)


def _ok(data):
    return jsonify({"ok": True, "data": data, "error": None})


def _err(message: str, status: int = 400):
    return jsonify({"ok": False, "data": None, "error": message}), status


@prices_bp.get("/api/prices")
def current_prices():
    """
    Return live prices for a comma-separated list of tickers.
    Query param: tickers=AAPL,MSFT,BTC-USD
    """
    raw = request.args.get("tickers", "")
    tickers = [t.strip().upper() for t in raw.split(",") if t.strip()]
    if not tickers:
        return _err("Provide at least one ticker via ?tickers=")

    try:
        data = get_prices(tickers)
        return _ok(data)
    except Exception as exc:
        return _err(str(exc), 500)


@prices_bp.get("/api/prices/history/<ticker>")
def price_history(ticker: str):
    """
    Return OHLCV history for a single ticker, enriched with purchase metadata.

    Query param: period=6mo (default). Options: 1mo, 3mo, 6mo, 1y, 2y, 5y.
    Response includes purchase_points: list of { date, price, avg_cost, quantity }
    so the frontend can render a marker on the chart at the exact purchase date.
    """
    period = request.args.get("period", "6mo")
    ticker_upper = ticker.upper()

    try:
        history = get_history(ticker_upper, period)

        # Find the asset in the DB to get purchase metadata
        assets = get_all_assets()
        asset = next((a for a in assets if a["ticker"] == ticker_upper), None)

        purchase_point = None
        if asset and asset.get("purchase_date"):
            purchase_date = asset["purchase_date"]
            # Find the closest trading day at or after the purchase date in the history
            candidates = [h for h in history if h["date"] >= purchase_date]
            if candidates:
                match = candidates[0]
                purchase_point = {
                    "date": match["date"],
                    "price": match["close"],
                    "avg_cost": asset["avg_cost"],
                    "quantity": asset["quantity"],
                }

        return _ok({
            "ticker": ticker_upper,
            "period": period,
            "history": history,
            "purchase_point": purchase_point,
        })
    except ValueError as exc:
        return _err(str(exc), 404)
    except Exception as exc:
        return _err(str(exc), 500)

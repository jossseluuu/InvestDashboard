"""Blueprint for /api/portfolio — CRUD endpoints for portfolio assets."""

from flask import Blueprint, jsonify, request
from models.asset import create_asset, delete_asset, get_all_assets, get_asset_by_id, update_asset
from services.market_service import get_prices

portfolio_bp = Blueprint("portfolio", __name__)


def _ok(data):
    return jsonify({"ok": True, "data": data, "error": None})


def _err(message: str, status: int = 400):
    return jsonify({"ok": False, "data": None, "error": message}), status


@portfolio_bp.get("/api/portfolio")
def list_assets():
    """Return all assets enriched with current price data."""
    try:
        assets = get_all_assets()
        if not assets:
            return _ok([])

        tickers = [a["ticker"] for a in assets]
        prices = get_prices(tickers)

        enriched = []
        for asset in assets:
            price_data = prices.get(asset["ticker"], {})
            enriched.append(
                {
                    **asset,
                    "current_price": price_data.get("price", None),
                    "change_pct_today": price_data.get("change_pct", None),
                }
            )
        return _ok(enriched)
    except Exception as exc:
        return _err(str(exc), 500)


@portfolio_bp.post("/api/portfolio")
def add_asset():
    """Add a new asset to the portfolio."""
    body = request.get_json(silent=True) or {}

    required = ["ticker", "name", "avg_cost"]
    missing = [f for f in required if f not in body]
    if missing:
        return _err(f"Missing fields: {', '.join(missing)}")

    input_mode = body.get("input_mode", "units")
    if input_mode not in ("units", "amount"):
        return _err("input_mode must be 'units' or 'amount'")

    try:
        avg_cost = float(body["avg_cost"])
    except (TypeError, ValueError):
        return _err("avg_cost must be a number")

    if avg_cost <= 0:
        return _err("avg_cost must be greater than 0")

    # Resolve quantity from either units or total amount invested
    if input_mode == "amount":
        try:
            amount = float(body.get("amount_invested", 0))
        except (TypeError, ValueError):
            return _err("amount_invested must be a number")
        if amount <= 0:
            return _err("amount_invested must be greater than 0")
        quantity = amount / avg_cost
        amount_invested = amount
    else:
        try:
            quantity = float(body.get("quantity", 0))
        except (TypeError, ValueError):
            return _err("quantity must be a number")
        if quantity <= 0:
            return _err("quantity must be greater than 0")
        amount_invested = quantity * avg_cost

    asset_type = body.get("asset_type", "stock")
    if asset_type not in ("stock", "etf", "crypto"):
        return _err("asset_type must be one of: stock, etf, crypto")

    try:
        asset = create_asset(
            ticker=body["ticker"],
            name=body["name"],
            quantity=quantity,
            avg_cost=avg_cost,
            currency=body.get("currency", "USD"),
            asset_type=asset_type,
            input_mode=input_mode,
            amount_invested=amount_invested,
            purchase_date=body.get("purchase_date") or None,
            notes=body.get("notes") or None,
        )
        return _ok(asset), 201
    except Exception as exc:
        if "UNIQUE constraint" in str(exc):
            return _err(f"Ticker '{body['ticker'].upper()}' already exists in portfolio")
        return _err(str(exc), 500)


@portfolio_bp.put("/api/portfolio/<int:asset_id>")
def edit_asset(asset_id: int):
    """Update quantity and/or avg_cost of an existing asset."""
    asset = get_asset_by_id(asset_id)
    if not asset:
        return _err("Asset not found", 404)

    body = request.get_json(silent=True) or {}

    try:
        quantity = float(body.get("quantity", asset["quantity"]))
        avg_cost = float(body.get("avg_cost", asset["avg_cost"]))
    except (TypeError, ValueError):
        return _err("quantity and avg_cost must be numbers")

    if quantity <= 0:
        return _err("quantity must be greater than 0")
    if avg_cost <= 0:
        return _err("avg_cost must be greater than 0")

    try:
        updated = update_asset(
            asset_id, quantity, avg_cost,
            purchase_date=body.get("purchase_date") or asset.get("purchase_date"),
            notes=body.get("notes") or asset.get("notes"),
        )
        return _ok(updated)
    except Exception as exc:
        return _err(str(exc), 500)


@portfolio_bp.delete("/api/portfolio/<int:asset_id>")
def remove_asset(asset_id: int):
    """Remove an asset from the portfolio."""
    try:
        removed = delete_asset(asset_id)
        if not removed:
            return _err("Asset not found", 404)
        return _ok({"deleted": asset_id})
    except Exception as exc:
        return _err(str(exc), 500)

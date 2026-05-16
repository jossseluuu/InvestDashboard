"""Blueprint for /api/performance — global portfolio metrics and history."""

from flask import Blueprint, jsonify
from services.portfolio_service import calculate_performance, calculate_portfolio_history

performance_bp = Blueprint("performance", __name__)


def _ok(data):
    return jsonify({"ok": True, "data": data, "error": None})


def _err(message: str, status: int = 500):
    return jsonify({"ok": False, "data": None, "error": message}), status


@performance_bp.get("/api/performance")
def get_performance():
    """Return all portfolio performance metrics including per-asset breakdown."""
    try:
        metrics = calculate_performance()
        return _ok(metrics)
    except Exception as exc:
        return _err(str(exc))


@performance_bp.get("/api/performance/history")
def get_performance_history():
    """Return daily portfolio value time series from earliest purchase to today."""
    try:
        history = calculate_portfolio_history()
        return _ok(history)
    except Exception as exc:
        return _err(str(exc))

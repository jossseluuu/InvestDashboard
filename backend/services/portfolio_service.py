"""Portfolio calculation service — computes all metrics from DB assets + live prices."""

from datetime import date
import yfinance as yf

from models.asset import get_all_assets
from services.market_service import get_prices


def calculate_performance() -> dict:
    """
    Compute full portfolio performance metrics.

    Returns global totals, per-asset breakdown with live prices,
    and P&L since purchase date where available.
    """
    assets = get_all_assets()
    if not assets:
        return _empty_performance()

    tickers = [a["ticker"] for a in assets]
    prices = get_prices(tickers)

    enriched = []
    total_value = 0.0
    total_invested = 0.0

    for asset in assets:
        ticker = asset["ticker"]
        price_data = prices.get(ticker, {})
        current_price = price_data.get("price", asset["avg_cost"])
        change_pct = price_data.get("change_pct", 0.0)

        invested = asset["avg_cost"] * asset["quantity"]
        current = current_price * asset["quantity"]
        pnl_abs = current - invested
        pnl_pct = (pnl_abs / invested * 100) if invested else 0.0

        # P&L since purchase date (if recorded)
        pnl_since_purchase = _pnl_since_purchase(asset, current_price)

        total_value += current
        total_invested += invested

        enriched.append({
            **asset,
            "current_price": current_price,
            "current_value": round(current, 2),
            "invested_value": round(invested, 2),
            "pnl_abs": round(pnl_abs, 2),
            "pnl_pct": round(pnl_pct, 4),
            "change_pct_today": change_pct,
            "pnl_since_purchase": pnl_since_purchase,
            "weight": 0.0,
        })

    for item in enriched:
        item["weight"] = (
            round(item["current_value"] / total_value * 100, 2) if total_value else 0.0
        )

    pnl_abs = total_value - total_invested
    pnl_pct = (pnl_abs / total_invested * 100) if total_invested else 0.0

    best_today = max(enriched, key=lambda x: x["change_pct_today"], default=None)
    largest = max(enriched, key=lambda x: x["weight"], default=None)

    return {
        "total_value": round(total_value, 2),
        "total_invested": round(total_invested, 2),
        "pnl_abs": round(pnl_abs, 2),
        "pnl_pct": round(pnl_pct, 4),
        "best_today": (
            {"ticker": best_today["ticker"], "name": best_today["name"],
             "change_pct_today": best_today["change_pct_today"]}
            if best_today else None
        ),
        "largest_holding": (
            {"ticker": largest["ticker"], "name": largest["name"],
             "weight": largest["weight"]}
            if largest else None
        ),
        "assets": enriched,
    }


def calculate_portfolio_history() -> list[dict]:
    """
    Build a daily time series of total portfolio value from the earliest
    purchase date to today, using yFinance history.

    Each record: { date, total_value, total_invested, pnl_abs, pnl_pct }
    """
    assets = get_all_assets()
    if not assets:
        return []

    # Determine start date: earliest purchase_date or fallback to 1 year ago
    purchase_dates = [a["purchase_date"] for a in assets if a.get("purchase_date")]
    if purchase_dates:
        start = min(purchase_dates)
    else:
        from datetime import timedelta
        start = (date.today() - timedelta(days=365)).isoformat()

    # Fetch full history for each asset since start
    histories: dict[str, dict[str, float]] = {}
    for asset in assets:
        try:
            t = yf.Ticker(asset["ticker"])
            df = t.history(start=start)
            if not df.empty:
                histories[asset["ticker"]] = {
                    row_date.strftime("%Y-%m-%d"): row["Close"]
                    for row_date, row in df.iterrows()
                }
        except Exception:
            pass

    if not histories:
        return []

    # Build union of all trading dates
    all_dates = sorted({d for h in histories.values() for d in h})

    records = []
    for day in all_dates:
        total_value = 0.0
        total_invested = 0.0

        for asset in assets:
            ticker = asset["ticker"]
            purchase_date = asset.get("purchase_date")

            # Only include asset if it was already purchased on this day
            if purchase_date and day < purchase_date:
                continue

            ticker_history = histories.get(ticker, {})
            # Use last known close if exact date is missing (weekends/holidays)
            available = {d: p for d, p in ticker_history.items() if d <= day}
            if not available:
                continue

            price = available[max(available)]
            total_value += price * asset["quantity"]
            total_invested += asset["avg_cost"] * asset["quantity"]

        if total_invested > 0:
            pnl_abs = total_value - total_invested
            pnl_pct = (pnl_abs / total_invested) * 100
            records.append({
                "date": day,
                "total_value": round(total_value, 2),
                "total_invested": round(total_invested, 2),
                "pnl_abs": round(pnl_abs, 2),
                "pnl_pct": round(pnl_pct, 4),
            })

    return records


def _pnl_since_purchase(asset: dict, current_price: float) -> dict | None:
    """
    Compute P&L from the purchase date price to current price using yFinance.
    Returns None if no purchase_date is set.
    """
    purchase_date = asset.get("purchase_date")
    if not purchase_date:
        return None

    try:
        t = yf.Ticker(asset["ticker"])
        df = t.history(start=purchase_date)
        if df.empty:
            return None

        purchase_price = float(df.iloc[0]["Close"])
        pnl_abs = (current_price - purchase_price) * asset["quantity"]
        pnl_pct = ((current_price - purchase_price) / purchase_price * 100) if purchase_price else 0.0

        return {
            "purchase_price": round(purchase_price, 6),
            "pnl_abs": round(pnl_abs, 2),
            "pnl_pct": round(pnl_pct, 4),
        }
    except Exception:
        return None


def _empty_performance() -> dict:
    return {
        "total_value": 0.0,
        "total_invested": 0.0,
        "pnl_abs": 0.0,
        "pnl_pct": 0.0,
        "best_today": None,
        "largest_holding": None,
        "assets": [],
    }

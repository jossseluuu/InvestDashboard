"""Telegram notification service — sends the weekly portfolio summary."""

import requests
from datetime import date, timedelta
from config import Config
from services.portfolio_service import calculate_performance


def _next_monday() -> str:
    """Return the date string of the next Monday in Spanish long format."""
    today = date.today()
    days_until_monday = (7 - today.weekday()) % 7 or 7
    next_mon = today + timedelta(days=days_until_monday)
    months = [
        "enero", "febrero", "marzo", "abril", "mayo", "junio",
        "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
    ]
    return f"lunes {next_mon.day} de {months[next_mon.month - 1]}"


def _format_asset_line(asset: dict) -> str:
    """Format a single asset line for the Telegram message."""
    pnl_pct = asset.get("pnl_pct", 0.0)
    pnl_abs = asset.get("pnl_abs", 0.0)

    if pnl_pct > 0:
        emoji = "🟢"
        sign = "+"
    elif pnl_pct < 0:
        emoji = "🔴"
        sign = ""
    else:
        emoji = "⚪"
        sign = ""

    ticker = asset["ticker"].ljust(10)
    pct_str = f"{sign}{pnl_pct:.2f}%"
    abs_str = f"({sign}{pnl_abs:,.2f} €)"

    return f"   {emoji} {ticker} {pct_str:<10} {abs_str}"


def build_summary_message(metrics: dict) -> str:
    """Build the full Telegram message from performance metrics."""
    invested = metrics["total_invested"]
    value = metrics["total_value"]
    pnl_abs = metrics["pnl_abs"]
    pnl_pct = metrics["pnl_pct"]

    pnl_sign = "+" if pnl_abs >= 0 else ""
    pct_sign = "+" if pnl_pct >= 0 else ""

    asset_lines = "\n".join(
        _format_asset_line(a) for a in metrics.get("assets", [])
    )

    return (
        f"📊 InvestDashboard — Resumen semanal\n\n"
        f"💼 Portfolio total\n"
        f"   Invertido:    {invested:>12,.2f} €\n"
        f"   Valor actual: {value:>12,.2f} €\n"
        f"   P&L total:   {pnl_sign}{pnl_abs:>11,.2f} € ({pct_sign}{pnl_pct:.2f}%)\n\n"
        f"📈 Activos\n"
        f"{asset_lines}\n\n"
        f"📅 Próximo resumen: {_next_monday()}"
    )


def send_weekly_summary() -> bool:
    """
    Fetch live performance data and send the summary to Telegram.

    Returns True on success, False on failure.
    Raises if Telegram credentials are not configured.
    """
    token = Config.TELEGRAM_BOT_TOKEN
    chat_id = Config.TELEGRAM_CHAT_ID

    if not token or not chat_id:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set in .env"
        )

    try:
        metrics = calculate_performance()
        message = build_summary_message(metrics)

        url = f"https://api.telegram.org/bot{token}/sendMessage"
        response = requests.post(
            url,
            json={"chat_id": chat_id, "text": message},
            timeout=10,
        )
        response.raise_for_status()
        return True
    except requests.RequestException as exc:
        raise RuntimeError(f"Telegram API error: {exc}") from exc
    except Exception as exc:
        raise RuntimeError(f"Failed to send summary: {exc}") from exc

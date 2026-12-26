"""Performance & risk analytics on top of snapshots (C3, C4, C5, C8)."""

from __future__ import annotations

from datetime import date, timedelta

from domain import analytics as an
from domain.returns import calendar_returns, daily_returns, monthly_returns, period_returns, twr_index, xirr
from services import macro, prices
from services.snapshots import ensure_fresh, load

BENCHMARKS = {
    "IWDA.AS": "MSCI World (iShares Core, EUR)",
    "VWCE.DE": "FTSE All-World (Vanguard, EUR)",
    "SXR8.DE": "S&P 500 (iShares Core, EUR)",
    "^IBEX": "IBEX 35",
    "^STOXX50E": "Euro Stoxx 50",
    "EUNA.DE": "Bonos agregados globales (EUR hedged)",
}


def _series(household_id: int, start: date | None = None):
    ensure_fresh(household_id)
    snaps = load(household_id, start)
    values = [(s.date, float(s.net_worth)) for s in snaps]
    flows = {s.date: float(s.external_flow) for s in snaps if s.external_flow}
    return snaps, values, flows


def overview(household_id: int, benchmark: str | None = None) -> dict:
    snaps, values, flows = _series(household_id)
    if len(values) < 2:
        return {"empty": True, "points": len(values)}
    idx = twr_index(values, flows)
    rets = daily_returns(idx)
    rf = (macro.latest("ecb_dfr") or {}).get("value", 0.0) or 0.0
    first_d, last_d = values[0][0], values[-1][0]
    # money-weighted: investor flows are negative of external flows, final value positive
    inv_flows = [(d, -f) for d, f in flows.items()]
    if first_d not in flows and values[0][1]:
        inv_flows.insert(0, (first_d, -values[0][1]))
    mwr = xirr(inv_flows + [(last_d, values[-1][1])])
    out = {
        "empty": False,
        "start": first_d.isoformat(), "end": last_d.isoformat(),
        "twr_index": [{"date": d.isoformat(), "value": round(v, 4)} for d, v in idx],
        "net_worth": [{"date": s.date.isoformat(), "net_worth": float(s.net_worth),
                       "assets": float(s.assets_total), "liabilities": float(s.liabilities_total),
                       "invested": float(s.invested_total), "flow": float(s.external_flow),
                       "by_class": {k: float(v) for k, v in ((s.breakdown or {}).get("by_class") or {}).items()}}
                      for s in snaps],
        "periods": period_returns(idx),
        "calendar": calendar_returns(idx),
        "monthly": monthly_returns(idx),
        "xirr_pct": mwr,
        "net_contributions": sum(flows.values()),
        "risk": {
            "volatility_pct": an.volatility(rets),
            "sharpe": an.sharpe(rets, rf),
            "sortino": an.sortino(rets, rf),
            "risk_free_pct": rf,
            **an.max_drawdown(idx),
        },
    }
    for k in ("peak_date", "trough_date"):
        if out["risk"].get(k):
            out["risk"][k] = out["risk"][k].isoformat()
    # real return (inflation-adjusted) since start
    defl = macro.cpi_deflator(last_d, first_d)
    if defl:
        nominal = idx[-1][1] / idx[0][1]
        out["real_return_pct"] = (nominal / defl - 1) * 100
        out["inflation_period_pct"] = (defl - 1) * 100
    out["inflation_yoy_pct"] = macro.inflation_yoy()
    if benchmark:
        out["benchmark"] = compare_benchmark(benchmark, values, flows, idx)
    return out


def compare_benchmark(symbol: str, values, flows, idx) -> dict:
    start, end = values[0][0], values[-1][0]
    prices.ensure_history(symbol, start - timedelta(days=7), end)
    series = prices.history_series(symbol, start - timedelta(days=7), end)
    if len(series) < 2:
        return {"symbol": symbol, "name": BENCHMARKS.get(symbol, symbol), "available": False}

    def px(d):
        found = None
        for sd, v in series:
            if sd <= d:
                found = v
            else:
                break
        return found or series[0][1]

    base_px = px(start)
    bench_idx = [{"date": d.isoformat(), "value": px(d) / base_px * 100} for d, _ in idx]
    # "same flows" simulation: invest initial value and every external flow in the benchmark
    units = values[0][1] / base_px if base_px else 0
    for d, f in sorted(flows.items()):
        if d == start:
            continue
        units += f / px(d)
    sim_value = units * px(end)
    return {"symbol": symbol, "name": BENCHMARKS.get(symbol, symbol), "available": True, "index": bench_idx,
            "return_pct": (px(end) / base_px - 1) * 100, "same_flows_value": sim_value,
            "actual_value": values[-1][1], "difference": values[-1][1] - sim_value}


def correlations(book_holdings: list[dict], start: date) -> dict:
    series = {}
    for h in book_holdings:
        if h.get("symbol") and h.get("price_source") in ("yfinance", "history") and not h.get("is_liability"):
            s = prices.history_series(h["symbol"], start)
            if s:
                series[h["name"][:28]] = s
    return an.correlation_matrix(series)

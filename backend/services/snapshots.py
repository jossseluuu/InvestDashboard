"""Daily net-worth snapshots (A5): idempotent upserts, backfill on startup, dirty-range rebuilds.

When a past transaction changes, ``mark_dirty(household, date)`` records the earliest affected date;
``ensure_fresh`` rebuilds from there before history is served.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

from sqlalchemy import delete, select

from db import SessionLocal, session_scope
from models import Household, Snapshot
from services import prices
from services.valuation import Book

log = logging.getLogger(__name__)


def mark_dirty(household_id: int, from_date: date) -> None:
    hh = SessionLocal.get(Household, household_id)
    if not hh:
        return
    settings = dict(hh.settings or {})
    cur = settings.get("snapshots_dirty_from")
    if not cur or from_date.isoformat() < cur:
        settings["snapshots_dirty_from"] = from_date.isoformat()
        hh.settings = settings


def prefetch_history(book: Book, start: date) -> None:
    for symbol, source in book.market_symbols():
        try:
            prices.ensure_history(symbol, start - timedelta(days=7), date.today(), source)
        except Exception as exc:
            log.warning("prefetch %s: %s", symbol, exc)


def rebuild(household_id: int, start: date | None = None, end: date | None = None, fetch: bool = True) -> int:
    """Recompute snapshots in [start, end] for a household. Returns rows written."""
    s = SessionLocal
    book = Book(s, household_id)
    first = book.first_date()
    if first is None:
        s.execute(delete(Snapshot).where(Snapshot.household_id == household_id))
        s.commit()
        return 0
    start = max(start or first, first)
    end = end or date.today()
    if start > end:
        return 0
    if fetch:
        prefetch_history(book, start)
        prices.invalidate_cache()
    rows = book.series(start, end)
    s.execute(delete(Snapshot).where(Snapshot.household_id == household_id, Snapshot.date >= start,
                                     Snapshot.date <= end))
    for r in rows:
        s.add(Snapshot(household_id=household_id, date=r["date"], currency=book.base,
                       assets_total=r["assets_total"], liabilities_total=r["liabilities_total"],
                       net_worth=r["net_worth"], invested_total=r["invested_total"],
                       external_flow=r["external_flow"], breakdown={"by_class": r["by_class"]}, stale=r["stale"]))
    # anything before the first transaction is meaningless
    s.execute(delete(Snapshot).where(Snapshot.household_id == household_id, Snapshot.date < first))
    hh = s.get(Household, household_id)
    if hh:
        settings = dict(hh.settings or {})
        settings.pop("snapshots_dirty_from", None)
        settings["snapshots_rebuilt_at"] = date.today().isoformat()
        hh.settings = settings
    s.commit()
    return len(rows)


def ensure_fresh(household_id: int, fetch: bool = True) -> None:
    """Rebuild dirty range or missing days up to today."""
    s = SessionLocal
    hh = s.get(Household, household_id)
    if not hh:
        return
    dirty = (hh.settings or {}).get("snapshots_dirty_from")
    last = s.execute(select(Snapshot.date).where(Snapshot.household_id == household_id)
                     .order_by(Snapshot.date.desc()).limit(1)).scalar()
    if dirty:
        start = date.fromisoformat(dirty)
        if last:
            start = min(start, last + timedelta(days=1))
        rebuild(household_id, start, fetch=fetch)
    elif last is None:
        rebuild(household_id, None, fetch=fetch)
    elif last < date.today():
        rebuild(household_id, last - timedelta(days=3), fetch=fetch)  # re-value recent days (late prices)


def backfill_all() -> None:
    with session_scope() as s:
        ids = [h for (h,) in s.execute(select(Household.id))]
    for hid in ids:
        try:
            ensure_fresh(hid)
        except Exception as exc:
            log.exception("snapshot backfill household %s failed: %s", hid, exc)
            SessionLocal.rollback()
    SessionLocal.remove()


def load(household_id: int, start: date | None = None) -> list[Snapshot]:
    q = select(Snapshot).where(Snapshot.household_id == household_id)
    if start:
        q = q.where(Snapshot.date >= start)
    return list(SessionLocal.execute(q.order_by(Snapshot.date)).scalars())

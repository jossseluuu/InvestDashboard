"""Background jobs (G5). Every job is idempotent and isolated: one failure never stops the others.

Schedule (Europe/Madrid by default):
* FX ECB rates ............ weekdays 16:30 (ECB publishes ~16:00 CET)
* Macro (HICP, DFR, Euribor) daily 07:00
* Quotes + snapshots ...... every 30 min during market hours, plus 23:30 close
* Alerts .................. every 15 min
* Bank / exchange sync .... every 6 h (only connections that exist)
* Summaries ............... Monday 09:00 weekly, 1st of month 09:00 monthly
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from functools import wraps

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select

from config import Config
from db import SessionLocal

log = logging.getLogger("scheduler")


def _job(app):
    def deco(fn):
        @wraps(fn)
        def run():
            with app.app_context():
                try:
                    fn()
                except Exception:  # noqa: BLE001 — a background job must never crash the scheduler
                    log.exception("job %s failed", getattr(fn, "__name__", "job"))
                    SessionLocal.rollback()
                finally:
                    SessionLocal.remove()
        return run
    return deco


def _households() -> list[int]:
    from models import Household
    return list(SessionLocal.execute(select(Household.id)).scalars())


def job_fx():
    from services import fx
    fx.sync_ecb()
    fx.reload_index()


def job_fx_full():
    from services import fx
    fx.sync_ecb(full=True)
    fx.reload_index()


def job_macro():
    from services import macro
    macro.sync_all()


def job_prices():
    from services import prices
    from services.snapshots import ensure_fresh
    from services.valuation import Book
    seen = set()
    for hh in _households():
        for sym, src in Book(SessionLocal, hh).market_symbols():
            if (sym, src) not in seen:
                seen.add((sym, src))
                prices.get_quote(sym, src, max_age=timedelta(minutes=10))
        ensure_fresh(hh)


def job_alerts():
    from services.alerts import evaluate_all
    evaluate_all()


def job_sync_connections():
    from models import BankConnection, ExchangeConnection
    from services import integrations as integ
    for c in SessionLocal.execute(select(BankConnection).where(BankConnection.status == "linked")).scalars().all():
        if c.valid_until and c.valid_until < datetime.utcnow():
            c.status = "expired"
            SessionLocal.commit()
            continue
        try:
            integ.sync_bank(c)
        except Exception as exc:  # noqa: BLE001
            SessionLocal.rollback()
            c.last_error = str(exc)[:500]
            SessionLocal.commit()
    for c in SessionLocal.execute(select(ExchangeConnection)).scalars().all():
        try:
            integ.sync_exchange(c)
        except Exception as exc:  # noqa: BLE001
            SessionLocal.rollback()
            c.last_error = str(exc)[:500]
            SessionLocal.commit()


def job_weekly():
    from services.alerts import send_summaries
    send_summaries("semanal")


def job_monthly():
    from services.alerts import send_summaries
    send_summaries("mensual")


def job_backfill():
    from services.snapshots import backfill_all
    backfill_all()


def create_scheduler(app) -> BackgroundScheduler:
    s = BackgroundScheduler(timezone=Config.SCHEDULER_TIMEZONE,
                            job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 3600})
    if not Config.OFFLINE:
        s.add_job(_job(app)(job_fx), CronTrigger(day_of_week="mon-fri", hour=16, minute=30), id="fx")
        s.add_job(_job(app)(job_macro), CronTrigger(hour=7, minute=0), id="macro")
        s.add_job(_job(app)(job_prices), CronTrigger(day_of_week="mon-fri", hour="9-22", minute="*/30"), id="prices")
        s.add_job(_job(app)(job_prices), CronTrigger(hour=23, minute=30), id="prices_close")
        s.add_job(_job(app)(job_sync_connections), IntervalTrigger(hours=6), id="connections")
    s.add_job(_job(app)(job_alerts), IntervalTrigger(minutes=15), id="alerts")
    s.add_job(_job(app)(job_weekly), CronTrigger(day_of_week="mon", hour=9, minute=0), id="weekly")
    s.add_job(_job(app)(job_monthly), CronTrigger(day=1, hour=9, minute=0), id="monthly")
    return s


def startup_tasks(app) -> None:
    """Run once after boot in a daemon thread: load FX/macro if missing, then backfill snapshots."""
    if not Config.OFFLINE:
        from services import fx, macro
        with app.app_context():
            has_fx = bool(fx.status().get("last_date"))
            has_macro = any(macro.last_sync().values())
            SessionLocal.remove()
        _job(app)(job_fx if has_fx else job_fx_full)()
        if not has_macro:
            _job(app)(job_macro)()
    _job(app)(job_backfill)()

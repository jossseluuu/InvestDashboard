"""APScheduler setup — weekly Telegram summary every Monday at 09:00."""

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from config import Config


def _send_summary_job():
    """Wrapper so import errors surface cleanly in the scheduler thread."""
    try:
        from services.telegram_service import send_weekly_summary
        send_weekly_summary()
        print("[scheduler] Weekly summary sent successfully.")
    except Exception as exc:
        print(f"[scheduler] Failed to send weekly summary: {exc}")


def create_scheduler() -> BackgroundScheduler:
    """
    Build and return a configured BackgroundScheduler.

    The caller is responsible for calling .start() and .shutdown().
    """
    scheduler = BackgroundScheduler(timezone=Config.SCHEDULER_TIMEZONE)
    scheduler.add_job(
        _send_summary_job,
        trigger=CronTrigger(day_of_week="mon", hour=9, minute=0),
        id="weekly_summary",
        replace_existing=True,
    )
    return scheduler

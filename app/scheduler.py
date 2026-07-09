from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import get_settings
from app.db import session_scope

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None


def _run_pipeline_job() -> None:
    from jobs.pipeline import run_pipeline

    with session_scope() as session:
        try:
            run_pipeline(session)
        except Exception:
            logger.exception("Scheduled pipeline run failed")


def start_scheduler() -> None:
    global _scheduler
    settings = get_settings()
    _scheduler = BackgroundScheduler(timezone=settings.tz)
    _scheduler.add_job(
        _run_pipeline_job,
        trigger=CronTrigger(
            day_of_week=settings.schedule_cron_day_of_week,
            hour=settings.schedule_cron_hour,
            minute=settings.schedule_cron_minute,
        ),
        id="weekly_pipeline",
        replace_existing=True,
    )
    _scheduler.start()
    logger.info(
        "Scheduler started: weekly pipeline on %s at %02d:%02d %s",
        settings.schedule_cron_day_of_week, settings.schedule_cron_hour,
        settings.schedule_cron_minute, settings.tz,
    )


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None

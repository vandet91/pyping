import logging
from datetime import datetime, timedelta
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import delete
from app.database import async_session_maker

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler(job_defaults={"coalesce": True, "misfire_grace_time": 30})
JOB_ID = "ping_all_devices"
CLEANUP_JOB_ID = "clean_old_logs"


async def _ping_job():
    async with async_session_maker() as session:
        from app.services.ping_service import run_ping_cycle
        try:
            await run_ping_cycle(session)
        except Exception:
            logger.exception("Ping cycle error")


async def clean_old_logs() -> int:
    """Delete ping logs older than log_retention_days. 0 keeps everything."""
    from app.models.ping_log import PingLog
    from app.services.ping_service import get_setting
    async with async_session_maker() as session:
        days = int(await get_setting(session, "log_retention_days", "0"))
        if days <= 0:
            return 0
        result = await session.execute(
            delete(PingLog).where(PingLog.timestamp < datetime.utcnow() - timedelta(days=days))
        )
        await session.commit()
        if result.rowcount:
            logger.info(f"Deleted {result.rowcount} ping logs older than {days} days")
        return result.rowcount


async def _cleanup_job():
    try:
        await clean_old_logs()
    except Exception:
        logger.exception("Log cleanup error")


async def start_scheduler(interval_seconds: int = 60) -> None:
    """Always runs; when auto-ping is off, a cycle only pings the 'always ping' devices."""
    if scheduler.running:
        return
    scheduler.add_job(_ping_job, trigger=IntervalTrigger(seconds=interval_seconds), id=JOB_ID, replace_existing=True)
    scheduler.add_job(_cleanup_job, trigger=IntervalTrigger(hours=6), id=CLEANUP_JOB_ID, replace_existing=True)
    scheduler.start()
    logger.info(f"Scheduler started with interval={interval_seconds}s")


async def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")


async def set_enabled(enabled: bool) -> None:
    """Turn auto-ping on or off. Saved in the settings, so it survives a restart."""
    from app.models.setting import AppSetting
    async with async_session_maker() as session:
        setting = await session.get(AppSetting, "scheduler_enabled")
        if setting:
            setting.value = "true" if enabled else "false"
            await session.commit()
    logger.info(f"Auto-ping {'enabled' if enabled else 'disabled'}")


async def trigger_now() -> list:
    """Manual trigger — always pings all active devices regardless of scheduler state."""
    async with async_session_maker() as session:
        from app.services.ping_service import run_ping_cycle
        return await run_ping_cycle(session, force=True)


def reschedule(interval_seconds: int) -> None:
    if scheduler.running:
        scheduler.reschedule_job(JOB_ID, trigger=IntervalTrigger(seconds=interval_seconds))
        logger.info(f"Scheduler rescheduled to {interval_seconds}s")

import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import async_session_maker

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()
JOB_ID = "ping_all_devices"


async def _ping_job():
    async with async_session_maker() as session:
        from app.services.ping_service import run_ping_cycle
        try:
            await run_ping_cycle(session)
        except Exception as e:
            logger.error(f"Ping cycle error: {e}")


async def start_scheduler(interval_seconds: int = 60) -> None:
    if scheduler.running:
        return
    scheduler.add_job(_ping_job, trigger=IntervalTrigger(seconds=interval_seconds), id=JOB_ID, replace_existing=True)
    scheduler.start()
    logger.info(f"Scheduler started with interval={interval_seconds}s")


async def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")


def pause_scheduler() -> None:
    if scheduler.running:
        scheduler.pause()
        logger.info("Scheduler paused")


def resume_scheduler() -> None:
    if scheduler.running:
        scheduler.resume()
        logger.info("Scheduler resumed")


async def trigger_now() -> None:
    """Manual trigger — always pings all active devices regardless of scheduler state."""
    async with async_session_maker() as session:
        from app.services.ping_service import run_ping_cycle
        try:
            await run_ping_cycle(session, force=True)
        except Exception as e:
            logger.error(f"Manual ping cycle error: {e}")


def reschedule(interval_seconds: int) -> None:
    if scheduler.running:
        scheduler.reschedule_job(JOB_ID, trigger=IntervalTrigger(seconds=interval_seconds))
        logger.info(f"Scheduler rescheduled to {interval_seconds}s")


def is_running() -> bool:
    return scheduler.running and not scheduler.state == 2

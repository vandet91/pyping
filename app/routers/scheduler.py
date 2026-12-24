from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_admin, require_viewer
from app.database import get_async_session
from app.scheduler import tasks
from app.services.ping_service import get_setting
from app.utils.response import ok

router = APIRouter(prefix="/scheduler", tags=["scheduler"])


@router.get("/status", response_model=dict)
async def status(session: AsyncSession = Depends(get_async_session), user=Depends(require_viewer)):
    enabled = (await get_setting(session, "scheduler_enabled", "true")).lower() == "true"
    job = tasks.scheduler.get_job(tasks.JOB_ID) if tasks.scheduler.running else None
    return ok({
        "running": tasks.scheduler.running and enabled,
        "paused": not enabled,
        "next_run": job.next_run_time.isoformat() if job and job.next_run_time else None,
        "interval_seconds": int(job.trigger.interval.total_seconds()) if job else None,
    })


@router.post("/pause", response_model=dict)
async def pause(user=Depends(require_admin)):
    await tasks.set_enabled(False)
    return ok(message="Auto-ping paused")


@router.post("/resume", response_model=dict)
async def resume(user=Depends(require_admin)):
    await tasks.set_enabled(True)
    return ok(message="Auto-ping resumed")


@router.post("/trigger", response_model=dict)
async def trigger(user=Depends(require_admin)):
    results = await tasks.trigger_now()
    online = sum(1 for r in results if r.status.value == "online")
    return ok({"total": len(results), "online": online, "offline": len(results) - online},
              f"Pinged {len(results)} devices — {online} online, {len(results) - online} offline")

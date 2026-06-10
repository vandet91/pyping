from fastapi import APIRouter, Depends
from app.auth.dependencies import require_admin, require_viewer
from app.utils.response import ok

router = APIRouter(prefix="/scheduler", tags=["scheduler"])


@router.get("/status", response_model=dict)
async def status(user=Depends(require_viewer)):
    from app.scheduler.tasks import scheduler, JOB_ID
    job = scheduler.get_job(JOB_ID) if scheduler.running else None
    next_run = None
    interval_seconds = None
    if job:
        next_run = job.next_run_time.isoformat() if job.next_run_time else None
        # Extract interval from trigger
        try:
            interval_seconds = int(job.trigger.interval.total_seconds())
        except Exception:
            interval_seconds = None
    return ok({
        "running": scheduler.running,
        "paused": scheduler.state == 2,  # STATE_PAUSED = 2
        "next_run": next_run,
        "interval_seconds": interval_seconds,
    })


@router.post("/pause", response_model=dict)
async def pause(user=Depends(require_admin)):
    from app.scheduler.tasks import pause_scheduler
    pause_scheduler()
    return ok(message="Scheduler paused")


@router.post("/resume", response_model=dict)
async def resume(user=Depends(require_admin)):
    from app.scheduler.tasks import resume_scheduler
    resume_scheduler()
    return ok(message="Scheduler resumed")


@router.post("/trigger", response_model=dict)
async def trigger(user=Depends(require_admin)):
    from app.scheduler.tasks import trigger_now
    await trigger_now()
    return ok(message="Ping cycle triggered")

from fastapi import APIRouter, Depends
from app.auth.dependencies import require_admin
from app.utils.response import ok

router = APIRouter(prefix="/scheduler", tags=["scheduler"])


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

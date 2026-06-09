from datetime import datetime, timedelta
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.database import get_async_session
from app.models.device import Device, DeviceStatus
from app.models.ping_log import PingLog, PingStatus
from app.auth.dependencies import require_viewer
from app.utils.response import ok

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/stats", response_model=dict)
async def dashboard_stats(session: AsyncSession = Depends(get_async_session), user=Depends(require_viewer)):
    total_result = await session.execute(select(func.count(Device.id)))
    total = total_result.scalar_one()

    online_result = await session.execute(select(func.count(Device.id)).where(Device.status == DeviceStatus.online))
    online = online_result.scalar_one()

    offline_result = await session.execute(select(func.count(Device.id)).where(Device.status == DeviceStatus.offline))
    offline = offline_result.scalar_one()

    avg_result = await session.execute(
        select(func.avg(Device.last_response_ms)).where(Device.last_response_ms != None)
    )
    avg_ms = avg_result.scalar_one()

    cutoff = datetime.utcnow() - timedelta(hours=24)
    hist_result = await session.execute(
        select(PingLog.timestamp, PingLog.status, PingLog.response_ms)
        .where(PingLog.timestamp >= cutoff)
        .order_by(PingLog.timestamp)
    )
    history = [{"ts": str(r.timestamp), "status": r.status.value if hasattr(r.status, "value") else r.status, "ms": r.response_ms} for r in hist_result]

    return ok({
        "total_devices": total,
        "online": online,
        "offline": offline,
        "unknown": total - online - offline,
        "avg_response_ms": round(avg_ms, 2) if avg_ms else None,
        "ping_history_24h": history,
    })

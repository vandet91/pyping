from datetime import datetime, timedelta
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.database import get_async_session
from app.models.device import Device, DeviceStatus
from app.models.incident import Incident
from app.auth.dependencies import require_viewer
from app.services.alert_service import silenced_device_ids
from app.services.report_service import history, uptime
from app.utils.response import ok

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/stats", response_model=dict)
async def dashboard_stats(session: AsyncSession = Depends(get_async_session), user=Depends(require_viewer)):
    devices = (await session.execute(select(Device).order_by(Device.location, Device.no))).scalars().all()
    silenced = await silenced_device_ids(session)
    active = [d for d in devices if d.is_active]
    online = sum(1 for d in active if d.status == DeviceStatus.online)
    offline = sum(1 for d in active if d.status == DeviceStatus.offline)
    times = [d.last_response_ms for d in active if d.last_response_ms is not None]
    open_incidents = (await session.execute(
        select(func.count(Incident.id)).join(Device).where(Incident.resolved_at.is_(None), Device.is_active == True)
    )).scalar_one()

    return ok({
        "total_devices": len(devices),
        "online": online,
        "offline": offline,
        "unknown": len(active) - online - offline,
        "inactive": len(devices) - len(active),
        "avg_response_ms": round(sum(times) / len(times), 2) if times else None,
        "uptime_24h": await uptime(session, datetime.utcnow() - timedelta(hours=24)),
        "open_incidents": open_incidents,
        "history_24h": await history(session),
        "devices": [{
            "id": d.id, "name": d.name, "ip": d.ip, "location": d.location,
            "status": getattr(d.status, "value", d.status), "response_ms": d.last_response_ms,
            "silenced": None in silenced or d.id in silenced,
        } for d in active],
    })

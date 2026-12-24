from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_admin, require_viewer
from app.database import get_async_session
from app.models.device import Device
from app.models.incident import Incident, MaintenanceWindow
from app.utils.response import ok

router = APIRouter(tags=["incidents"])


def _incident(i: Incident, d: Device) -> dict:
    return {
        "id": i.id, "device_id": d.id, "device_name": d.name, "device_ip": d.ip, "location": d.location,
        "started_at": i.started_at, "resolved_at": i.resolved_at, "cause": i.cause,
        "duration_seconds": int(((i.resolved_at or datetime.utcnow()) - i.started_at).total_seconds()),
        "acknowledged_at": i.acknowledged_at, "acknowledged_by": i.acknowledged_by, "note": i.note,
    }


@router.get("/incidents", response_model=dict)
async def list_incidents(
    state: str = Query("all", pattern="^(all|open|resolved)$"),
    device_id: int | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_async_session),
    user=Depends(require_viewer),
):
    q = select(Incident, Device).join(Device, Incident.device_id == Device.id)
    if state == "open":
        q = q.where(Incident.resolved_at.is_(None))
    elif state == "resolved":
        q = q.where(Incident.resolved_at.is_not(None))
    if device_id:
        q = q.where(Incident.device_id == device_id)
    total = (await session.execute(select(func.count()).select_from(q.with_only_columns(Incident.id).subquery()))).scalar_one()
    rows = await session.execute(
        q.order_by(Incident.resolved_at.is_not(None), Incident.started_at.desc())
        .offset((page - 1) * page_size).limit(page_size)
    )
    return ok([_incident(i, d) for i, d in rows], pagination={
        "total": total, "page": page, "page_size": page_size, "total_pages": max(1, -(-total // page_size)),
    })


class Acknowledge(BaseModel):
    note: str = Field("", max_length=1000)


@router.post("/incidents/{incident_id}/acknowledge", response_model=dict)
async def acknowledge(incident_id: int, body: Acknowledge, session: AsyncSession = Depends(get_async_session), user=Depends(require_admin)):
    incident = await session.get(Incident, incident_id)
    if not incident:
        raise HTTPException(404, "Incident not found")
    incident.acknowledged_at = datetime.utcnow()
    incident.acknowledged_by = user.email
    incident.note = body.note or None
    await session.commit()
    return ok(message="Incident acknowledged")


class MaintenanceCreate(BaseModel):
    device_id: int | None = None
    minutes: int = Field(ge=1, le=43200)
    reason: str = Field("", max_length=255)


@router.get("/maintenance", response_model=dict)
async def list_maintenance(session: AsyncSession = Depends(get_async_session), user=Depends(require_viewer)):
    rows = await session.execute(
        select(MaintenanceWindow, Device.name)
        .outerjoin(Device, MaintenanceWindow.device_id == Device.id)
        .where(MaintenanceWindow.ends_at > datetime.utcnow())
        .order_by(MaintenanceWindow.ends_at)
    )
    return ok([{
        "id": w.id, "device_id": w.device_id, "device_name": name, "starts_at": w.starts_at,
        "ends_at": w.ends_at, "reason": w.reason, "created_by": w.created_by,
    } for w, name in rows])


async def start_maintenance(session: AsyncSession, device_id: int | None, minutes: int, reason: str, created_by: str) -> MaintenanceWindow:
    now = datetime.utcnow()
    window = MaintenanceWindow(device_id=device_id, starts_at=now, ends_at=now + timedelta(minutes=minutes),
                               reason=reason, created_by=created_by)
    session.add(window)
    await session.commit()
    return window


@router.post("/maintenance", response_model=dict)
async def create_maintenance(body: MaintenanceCreate, session: AsyncSession = Depends(get_async_session), user=Depends(require_admin)):
    if body.device_id is not None and not await session.get(Device, body.device_id):
        raise HTTPException(404, "Device not found")
    window = await start_maintenance(session, body.device_id, body.minutes, body.reason, user.email)
    return ok({"id": window.id, "ends_at": window.ends_at}, f"Alerts silenced for {body.minutes} minutes")


@router.delete("/maintenance/{window_id}", response_model=dict)
async def end_maintenance(window_id: int, session: AsyncSession = Depends(get_async_session), user=Depends(require_admin)):
    window = await session.get(MaintenanceWindow, window_id)
    if not window:
        raise HTTPException(404, "Maintenance window not found")
    window.ends_at = datetime.utcnow()
    await session.commit()
    return ok(message="Maintenance ended — alerts are on again")

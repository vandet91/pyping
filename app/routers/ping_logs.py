from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, delete
from sqlalchemy.orm import joinedload
from app.database import get_async_session
from app.models.ping_log import PingLog
from app.models.device import Device
from app.auth.dependencies import require_viewer, require_admin
from app.utils.response import ok

router = APIRouter(prefix="/logs", tags=["logs"])


def _utc(value: datetime) -> datetime:
    """Timestamps are stored as UTC without a timezone; a value without one is taken as UTC."""
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value


@router.get("", response_model=dict)
async def list_logs(
    device_id: int | None = None,
    status: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    search: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_async_session),
    user=Depends(require_viewer),
):
    q = (
        select(PingLog)
        .options(joinedload(PingLog.device))
        .order_by(PingLog.timestamp.desc())
    )
    if device_id:
        q = q.where(PingLog.device_id == device_id)
    if status:
        q = q.where(PingLog.status == status)
    if date_from:
        q = q.where(PingLog.timestamp >= _utc(date_from))
    if date_to:
        q = q.where(PingLog.timestamp <= _utc(date_to))
    if search:
        q = q.join(Device, PingLog.device_id == Device.id).where(
            (Device.name.ilike(f"%{search}%")) | (Device.ip.ilike(f"%{search}%"))
        )

    count_result = await session.execute(select(func.count()).select_from(q.subquery()))
    total = count_result.scalar_one()
    q = q.offset((page - 1) * page_size).limit(page_size)
    result = await session.execute(q)
    logs = result.scalars().unique().all()
    total_pages = max(1, (total + page_size - 1) // page_size)

    data = []
    for l in logs:
        d = l.device
        data.append({
            "id": l.id,
            "device_id": l.device_id,
            "device_name": d.name if d else "—",
            "device_ip": d.ip if d else "—",
            "device_type": d.device_type if d else "—",
            "device_location": d.location or "—" if d else "—",
            "timestamp": l.timestamp.isoformat() if l.timestamp else None,
            "status": l.status.value if hasattr(l.status, "value") else l.status,
            "response_ms": l.response_ms,
            "error_msg": l.error_msg,
        })

    return ok(
        data,
        pagination={"total": total, "page": page, "page_size": page_size, "total_pages": total_pages},
    )


@router.delete("/clear", response_model=dict)
async def clear_logs(
    device_id: int | None = Query(None),
    older_than_days: int | None = Query(None),
    session: AsyncSession = Depends(get_async_session),
    user=Depends(require_admin),
):
    q = delete(PingLog)
    if device_id:
        q = q.where(PingLog.device_id == device_id)
    if older_than_days:
        cutoff = datetime.utcnow() - timedelta(days=older_than_days)
        q = q.where(PingLog.timestamp < cutoff)
    result = await session.execute(q)
    await session.commit()
    return ok({"deleted": result.rowcount}, f"Deleted {result.rowcount} log entries")

from datetime import datetime, timedelta
from sqlalchemy import select, func, case, extract, Integer
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.device import Device
from app.models.incident import Incident
from app.models.ping_log import PingLog, PingStatus

_EPOCH = datetime(1970, 1, 1)
_online = func.sum(case((PingLog.status == PingStatus.online, 1), else_=0))


def uptime_pct(online: int | None, total: int | None) -> float | None:
    return round(100 * (online or 0) / total, 2) if total else None


async def uptime(session: AsyncSession, since: datetime, device_id: int | None = None) -> float | None:
    q = select(_online, func.count(PingLog.id)).where(PingLog.timestamp >= since)
    if device_id is not None:
        q = q.where(PingLog.device_id == device_id)
    online, total = (await session.execute(q)).one()
    return uptime_pct(online, total)


async def history(session: AsyncSession, hours: int = 24, buckets: int = 48, device_id: int | None = None) -> list[dict]:
    """Checks grouped into equal time buckets, oldest first. Empty buckets are included with total=0."""
    size = hours * 3600 // buckets
    now = int((datetime.utcnow() - _EPOCH).total_seconds())
    first = now - now % size - size * (buckets - 1)
    epoch = extract("epoch", PingLog.timestamp).cast(Integer)
    bucket = (epoch - epoch % size).label("bucket")
    q = (
        select(bucket, func.avg(PingLog.response_ms), _online, func.count(PingLog.id))
        .where(PingLog.timestamp >= _EPOCH + timedelta(seconds=first))
        .group_by(bucket)
    )
    if device_id is not None:
        q = q.where(PingLog.device_id == device_id)
    rows = {int(b): (ms, on, n) for b, ms, on, n in await session.execute(q)}
    out = []
    for i in range(buckets):
        start = first + i * size
        ms, on, n = rows.get(start, (None, 0, 0))
        out.append({
            "ts": (_EPOCH + timedelta(seconds=start)).isoformat(),
            "avg_ms": round(ms, 2) if ms is not None else None,
            "online": int(on or 0), "offline": n - int(on or 0), "total": n,
        })
    return out


async def uptime_report(session: AsyncSession, days: int) -> list[dict]:
    """Per-device availability for the last `days` days, worst first."""
    now = datetime.utcnow()
    since = now - timedelta(days=days)
    checks = {
        row[0]: row[1:]
        for row in await session.execute(
            select(PingLog.device_id, _online, func.count(PingLog.id), func.avg(PingLog.response_ms), func.max(PingLog.response_ms))
            .where(PingLog.timestamp >= since).group_by(PingLog.device_id)
        )
    }
    outages: dict[int, list[float]] = {}
    for inc in (await session.execute(
        select(Incident).where((Incident.resolved_at.is_(None)) | (Incident.resolved_at >= since))
    )).scalars():
        seconds = ((inc.resolved_at or now) - max(inc.started_at, since)).total_seconds()
        outages.setdefault(inc.device_id, []).append(seconds)

    rows = []
    for d in (await session.execute(select(Device).order_by(Device.no))).scalars():
        online, total, avg_ms, max_ms = checks.get(d.id, (0, 0, None, None))
        downs = outages.get(d.id, [])
        rows.append({
            "id": d.id, "name": d.name, "ip": d.ip, "location": d.location,
            "device_type": getattr(d.device_type, "value", d.device_type),
            "checks": total, "uptime": uptime_pct(online, total),
            "avg_ms": round(avg_ms, 1) if avg_ms is not None else None,
            "max_ms": round(max_ms, 1) if max_ms is not None else None,
            "outages": len(downs), "downtime_seconds": int(sum(downs)),
        })
    # Devices without data go last.
    rows.sort(key=lambda r: (r["uptime"] is None, r["uptime"] if r["uptime"] is not None else 0))
    return rows

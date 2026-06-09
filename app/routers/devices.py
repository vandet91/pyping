from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.database import get_async_session
from app.models.device import Device
from app.models.ping_log import PingLog, PortScanResult
from app.schemas.device import DeviceCreate, DeviceRead, DeviceUpdate, PortScanResultRead
from app.schemas.ping_log import PingLogRead
from app.auth.dependencies import require_admin, require_viewer
from app.utils.response import ok, err

router = APIRouter(prefix="/devices", tags=["devices"])


@router.get("", response_model=dict)
async def list_devices(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
    device_type: str | None = None,
    search: str | None = None,
    session: AsyncSession = Depends(get_async_session),
    user=Depends(require_viewer),
):
    q = select(Device)
    if status:
        q = q.where(Device.status == status)
    if device_type:
        q = q.where(Device.device_type == device_type)
    if search:
        q = q.where((Device.name.ilike(f"%{search}%")) | (Device.ip.ilike(f"%{search}%")))
    count_result = await session.execute(select(func.count()).select_from(q.subquery()))
    total = count_result.scalar_one()
    q = q.order_by(Device.no).offset((page - 1) * page_size).limit(page_size)
    result = await session.execute(q)
    devices = result.scalars().all()
    total_pages = max(1, (total + page_size - 1) // page_size)
    return ok(
        [DeviceRead.model_validate(d) for d in devices],
        pagination={"total": total, "page": page, "page_size": page_size, "total_pages": total_pages},
    )


@router.post("", response_model=dict)
async def create_device(
    data: DeviceCreate,
    session: AsyncSession = Depends(get_async_session),
    user=Depends(require_admin),
):
    existing = await session.execute(select(Device).where((Device.name == data.name) | (Device.ip == data.ip)))
    if existing.scalar_one_or_none():
        return err("Device with this name or IP already exists")
    count_result = await session.execute(select(func.max(Device.no)))
    max_no = count_result.scalar_one() or 0
    device = Device(**data.model_dump(), no=max_no + 1)
    session.add(device)
    await session.commit()
    await session.refresh(device)
    return ok(DeviceRead.model_validate(device), "Device created")


@router.get("/locations", response_model=dict)
async def list_locations(session: AsyncSession = Depends(get_async_session), user=Depends(require_viewer)):
    from sqlalchemy import distinct
    result = await session.execute(select(distinct(Device.location)).where(Device.location != None).order_by(Device.location))
    locations = [r[0] for r in result.fetchall()]
    return ok(locations)


@router.get("/{device_id}", response_model=dict)
async def get_device(device_id: int, session: AsyncSession = Depends(get_async_session), user=Depends(require_viewer)):
    device = await session.get(Device, device_id)
    if not device:
        raise HTTPException(404, "Device not found")
    return ok(DeviceRead.model_validate(device))


@router.put("/{device_id}", response_model=dict)
async def update_device(
    device_id: int,
    data: DeviceUpdate,
    session: AsyncSession = Depends(get_async_session),
    user=Depends(require_admin),
):
    device = await session.get(Device, device_id)
    if not device:
        raise HTTPException(404, "Device not found")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(device, k, v)
    device.updated_at = datetime.utcnow()
    await session.commit()
    await session.refresh(device)
    return ok(DeviceRead.model_validate(device), "Device updated")


@router.delete("/{device_id}", response_model=dict)
async def delete_device(device_id: int, session: AsyncSession = Depends(get_async_session), user=Depends(require_admin)):
    device = await session.get(Device, device_id)
    if not device:
        raise HTTPException(404, "Device not found")
    await session.delete(device)
    await session.commit()
    return ok(message="Device deleted")


@router.post("/{device_id}/ping", response_model=dict)
async def manual_ping(device_id: int, session: AsyncSession = Depends(get_async_session), user=Depends(require_viewer)):
    from app.services.ping_service import ping_one
    from app.models.ping_log import PingLog
    device = await session.get(Device, device_id)
    if not device:
        raise HTTPException(404, "Device not found")
    status, ms, error = await ping_one(device)
    log = PingLog(device_id=device.id, status=status, response_ms=ms, error_msg=error)
    session.add(log)
    from app.models.device import DeviceStatus
    device.status = DeviceStatus(status.value)
    device.last_response_ms = ms
    if ms is not None:
        device.last_seen = datetime.utcnow()
    await session.commit()
    return ok({"status": status.value, "response_ms": ms, "error": error})


@router.post("/{device_id}/scan", response_model=dict)
async def port_scan(
    device_id: int,
    body: dict,
    session: AsyncSession = Depends(get_async_session),
    user=Depends(require_viewer),
):
    from app.services.port_scanner import scan_ports
    from app.models.setting import AppSetting
    device = await session.get(Device, device_id)
    if not device:
        raise HTTPException(404, "Device not found")
    ports_spec = body.get("ports", "common")
    max_result = await session.execute(select(AppSetting).where(AppSetting.key == "max_scan_ports"))
    max_s = max_result.scalar_one_or_none()
    max_ports = int(max_s.value) if max_s else 1000
    results = await scan_ports(device.ip, ports_spec, max_ports=max_ports)
    scan_records = [
        PortScanResult(device_id=device.id, port=r["port"], state=r["state"],
                       service_name=r["service_name"], response_ms=r["response_ms"])
        for r in results
    ]
    for r in scan_records:
        session.add(r)
    await session.commit()
    return ok(results)


@router.post("/ping-bulk", response_model=dict)
async def bulk_ping(
    body: dict,
    session: AsyncSession = Depends(get_async_session),
    user=Depends(require_viewer),
):
    """Ping multiple devices filtered by type, location, status, or IDs."""
    from app.services.ping_service import ping_one
    from app.models.device import DeviceStatus

    q = select(Device).where(Device.is_active == True)
    if body.get("device_type"):
        q = q.where(Device.device_type == body["device_type"])
    if body.get("location"):
        q = q.where(Device.location.ilike(f"%{body['location']}%"))
    if body.get("status"):
        q = q.where(Device.status == body["status"])
    if body.get("ids"):
        q = q.where(Device.id.in_(body["ids"]))
    if body.get("is_exception"):
        q = q.where(Device.is_exception == True)

    result = await session.execute(q)
    devices = result.scalars().all()

    if not devices:
        return ok([], "No matching devices found")

    import asyncio
    semaphore = asyncio.Semaphore(20)

    async def ping_one_device(device):
        async with semaphore:
            status, ms, error = await ping_one(device)
            log = PingLog(device_id=device.id, status=status, response_ms=ms, error_msg=error)
            session.add(log)
            device.status = DeviceStatus(status.value)
            device.last_response_ms = ms
            if status.value == "online":
                device.last_seen = datetime.utcnow()
            device.updated_at = datetime.utcnow()
            return {"id": device.id, "name": device.name, "ip": device.ip,
                    "status": status.value, "response_ms": ms, "error": error}

    results = await asyncio.gather(*[ping_one_device(d) for d in devices], return_exceptions=True)
    await session.commit()

    data = [r for r in results if not isinstance(r, Exception)]
    online = sum(1 for r in data if r["status"] == "online")
    offline = len(data) - online
    return ok(data, f"Pinged {len(data)} devices — {online} online, {offline} offline")


@router.get("/{device_id}/logs", response_model=dict)
async def device_logs(
    device_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_async_session),
    user=Depends(require_viewer),
):
    q = select(PingLog).where(PingLog.device_id == device_id).order_by(PingLog.timestamp.desc())
    count_result = await session.execute(select(func.count()).select_from(q.subquery()))
    total = count_result.scalar_one()
    q = q.offset((page - 1) * page_size).limit(page_size)
    result = await session.execute(q)
    logs = result.scalars().all()
    total_pages = max(1, (total + page_size - 1) // page_size)
    return ok(
        [PingLogRead.model_validate(l) for l in logs],
        pagination={"total": total, "page": page, "page_size": page_size, "total_pages": total_pages},
    )

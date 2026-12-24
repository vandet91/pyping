from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_admin
from app.database import get_async_session
from app.models.device import Device
from app.schemas.device import DeviceCreate
from app.services.discovery_service import discover, suggest_network
from app.utils.response import ok

router = APIRouter(prefix="/discovery", tags=["discovery"])


class ScanRequest(BaseModel):
    cidr: str


class AddRequest(BaseModel):
    devices: list[DeviceCreate] = Field(min_length=1, max_length=1024)


@router.get("/suggest", response_model=dict)
async def suggest(user=Depends(require_admin)):
    return ok({"cidr": suggest_network()})


@router.post("/scan", response_model=dict)
async def scan(body: ScanRequest, session: AsyncSession = Depends(get_async_session), user=Depends(require_admin)):
    try:
        found = await discover(body.cidr)
    except ValueError as e:
        raise HTTPException(400, str(e))
    known = {ip: name for ip, name in await session.execute(select(Device.ip, Device.name))}
    for f in found:
        f["known_as"] = known.get(f["ip"])
    return ok(found, f"{len(found)} hosts answered")


@router.post("/add", response_model=dict)
async def add(body: AddRequest, session: AsyncSession = Depends(get_async_session), user=Depends(require_admin)):
    existing = (await session.execute(select(Device.name, Device.ip))).all()
    names, ips = {n for n, _ in existing}, {ip for _, ip in existing}
    next_no = ((await session.execute(select(func.max(Device.no)))).scalar_one() or 0) + 1
    added, skipped = 0, []
    for d in body.devices:
        if d.name in names or d.ip in ips:
            skipped.append(f"{d.name} ({d.ip})")
            continue
        session.add(Device(**d.model_dump(), no=next_no))
        names.add(d.name)
        ips.add(d.ip)
        next_no += 1
        added += 1
    await session.commit()
    return ok({"added": added, "skipped": skipped}, f"Added {added} devices")

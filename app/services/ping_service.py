import asyncio
import re
import logging
import platform
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Iterable, NamedTuple, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.device import Device, DeviceStatus
from app.models.incident import Incident
from app.models.ping_log import PingLog, PingStatus
from app.models.setting import AppSetting

logger = logging.getLogger(__name__)

_IS_WINDOWS = platform.system().lower() == "windows"

# Pings block a thread each. The default executor has only a few threads (CPU count + 4),
# which would silently cap max_concurrent_pings, so pings get their own pool.
MAX_PING_THREADS = 200
_executor = ThreadPoolExecutor(max_workers=MAX_PING_THREADS, thread_name_prefix="ping")

# Scheduled, manual and Telegram pings can overlap; results are saved one batch at a time
# so an outage is never opened twice or an alert sent twice.
_record_lock = asyncio.Lock()


class PingResult(NamedTuple):
    device: Device
    status: PingStatus
    response_ms: Optional[float]
    error: Optional[str]


class PingConfig(NamedTuple):
    timeout_ms: int = 1000
    retries: int = 3
    max_concurrent: int = 50


def _parse_ping_ms(output: str) -> Optional[float]:
    patterns = [
        r"time[=<](\d+\.?\d*)\s*ms",
        r"Average\s*=\s*(\d+)ms",
        r"(\d+\.?\d*)\s*ms",
    ]
    for pattern in patterns:
        match = re.search(pattern, output, re.IGNORECASE)
        if match:
            return float(match.group(1))
    return None


def _is_reply(returncode: int, output: str) -> bool:
    """Whether the ping command's result means the target itself answered."""
    if returncode != 0:
        return False
    if not _IS_WINDOWS:
        return True
    # Windows also exits 0 when a router answers "Destination host unreachable".
    # Only a real echo reply carries a TTL (IPv4) or a round-trip time (IPv6).
    return "TTL=" in output.upper() or _parse_ping_ms(output) is not None


def _do_ping(ip: str, timeout_ms: int, retries: int) -> tuple[PingStatus, Optional[float], Optional[str]]:
    """Blocking ping — runs in a thread via run_in_executor."""
    if _IS_WINDOWS:
        cmd = ["ping", "-n", "1", "-w", str(timeout_ms), ip]
    else:
        timeout_s = max(1, timeout_ms // 1000)
        cmd = ["ping", "-c", "1", "-W", str(timeout_s), ip]

    last_error: Optional[str] = None
    total_timeout = (timeout_ms / 1000) + 1

    for _ in range(max(1, retries)):
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=total_timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if _is_reply(result.returncode, result.stdout):
                return PingStatus.online, _parse_ping_ms(result.stdout), None
            last_error = "Host unreachable"
        except subprocess.TimeoutExpired:
            last_error = "Timeout"
        except Exception as e:
            last_error = str(e)
            break

    return PingStatus.offline, None, last_error


async def ping_ip(ip: str, timeout_ms: int = 1000, retries: int = 3) -> tuple[PingStatus, Optional[float], Optional[str]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_executor, _do_ping, ip, timeout_ms, retries)


async def ping_one(
    device: Device, timeout_ms: int = 1000, retries: int = 3
) -> tuple[PingStatus, Optional[float], Optional[str]]:
    return await ping_ip(device.ip, timeout_ms, retries)


async def get_setting(session: AsyncSession, key: str, default: str) -> str:
    result = await session.execute(select(AppSetting.value).where(AppSetting.key == key))
    value = result.scalar_one_or_none()
    return default if value is None else value


async def load_config(session: AsyncSession) -> PingConfig:
    d = PingConfig()
    return PingConfig(
        timeout_ms=int(await get_setting(session, "ping_timeout_ms", str(d.timeout_ms))),
        retries=int(await get_setting(session, "ping_retries", str(d.retries))),
        max_concurrent=int(await get_setting(session, "max_concurrent_pings", str(d.max_concurrent))),
    )


async def _save_results(session: AsyncSession, results: list[PingResult]) -> list[PingResult]:
    """Write logs, device status and incidents. Devices deleted while being pinged are skipped."""
    ids = [r.device.id for r in results]
    fresh = await session.execute(
        select(Device).where(Device.id.in_(ids)).execution_options(populate_existing=True)
    )
    devices = {d.id: d for d in fresh.scalars()}
    open_q = await session.execute(
        select(Incident).where(Incident.device_id.in_(ids), Incident.resolved_at.is_(None))
    )
    open_incidents = {i.device_id: i for i in open_q.scalars()}

    now = datetime.utcnow()
    saved = []
    for r in results:
        device = devices.get(r.device.id)
        if device is None:
            continue
        session.add(PingLog(device_id=device.id, timestamp=now, status=r.status,
                            response_ms=r.response_ms, error_msg=r.error))
        device.status = DeviceStatus(r.status.value)
        device.last_response_ms = r.response_ms
        incident = open_incidents.get(device.id)
        if r.status == PingStatus.online:
            device.last_seen = now
            if incident:
                incident.resolved_at = now
        elif not incident:
            session.add(Incident(device_id=device.id, started_at=now, cause=r.error))
        saved.append(r._replace(device=device))
    await session.commit()
    return saved


async def ping_and_record(session: AsyncSession, devices: Iterable[Device]) -> list[PingResult]:
    """Ping devices, store the results and send any alerts. Every ping in the app goes through here."""
    from app.services.alert_service import collect_alerts, send_notifications

    devices = list(devices)
    if not devices:
        return []
    config = await load_config(session)
    semaphore = asyncio.Semaphore(max(1, config.max_concurrent))

    async def _one(device: Device) -> PingResult:
        async with semaphore:
            return PingResult(device, *await ping_one(device, config.timeout_ms, config.retries))

    results = await asyncio.gather(*[_one(d) for d in devices])

    async with _record_lock:
        saved = await _save_results(session, results)
        notifications = await collect_alerts(session, saved)
    # Sent after the lock is released: a slow mail server must not hold up the next ping cycle.
    await send_notifications(notifications)
    return saved


async def run_ping_cycle(session: AsyncSession, force: bool = False) -> list[PingResult]:
    """
    Run a full ping cycle.
    force=True  → always ping all active devices (used by manual trigger / Ping Now)
    force=False → respect scheduler_enabled; if disabled only ping exception devices
    """
    q = select(Device).where(Device.is_active == True)
    if not force:
        enabled = (await get_setting(session, "scheduler_enabled", "true")).lower() == "true"
        if not enabled:
            q = q.where(Device.is_exception == True)
    result = await session.execute(q)
    return await ping_and_record(session, result.scalars().all())

import asyncio
import re
import logging
import platform
import subprocess
from datetime import datetime
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.device import Device, DeviceStatus
from app.models.ping_log import PingLog, PingStatus

logger = logging.getLogger(__name__)

_IS_WINDOWS = platform.system().lower() == "windows"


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


def _do_ping(ip: str, timeout_ms: int, retries: int) -> tuple[PingStatus, Optional[float], Optional[str]]:
    """Blocking ping — runs in a thread via run_in_executor."""
    if _IS_WINDOWS:
        cmd = ["ping", "-n", "1", "-w", str(timeout_ms), ip]
    else:
        timeout_s = max(1, timeout_ms // 1000)
        cmd = ["ping", "-c", "1", "-W", str(timeout_s), ip]

    best_ms: Optional[float] = None
    last_error: Optional[str] = None
    total_timeout = (timeout_ms / 1000) + 1

    for _ in range(retries):
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=total_timeout,
            )
            if result.returncode == 0:
                ms = _parse_ping_ms(result.stdout)
                if best_ms is None or (ms is not None and ms < best_ms):
                    best_ms = ms
                return PingStatus.online, best_ms, None
            else:
                last_error = "Host unreachable"
        except subprocess.TimeoutExpired:
            last_error = "Timeout"
        except Exception as e:
            last_error = str(e)
            break

    return PingStatus.offline, None, last_error


async def ping_one(
    device: Device, timeout_ms: int = 1000, retries: int = 3
) -> tuple[PingStatus, Optional[float], Optional[str]]:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _do_ping, device.ip, timeout_ms, retries)


async def run_ping_cycle(session: AsyncSession, force: bool = False) -> None:
    """
    Run a full ping cycle.
    force=True  → always ping all active devices (used by manual trigger / Ping Now)
    force=False → respect scheduler_enabled; if disabled only ping exception devices
    """
    from app.services.alert_service import evaluate_alerts
    from app.models.setting import AppSetting

    async def get_setting(key: str, default: str) -> str:
        result = await session.execute(select(AppSetting).where(AppSetting.key == key))
        s = result.scalar_one_or_none()
        return s.value if s else default

    timeout_ms = int(await get_setting("ping_timeout_ms", "1000"))
    retries = int(await get_setting("ping_retries", "3"))
    max_concurrent = int(await get_setting("max_concurrent_pings", "50"))

    result = await session.execute(select(Device))
    devices = result.scalars().all()

    if force:
        # Manual trigger — always ping all active devices
        active = [d for d in devices if d.is_active]
    else:
        scheduler_enabled = (await get_setting("scheduler_enabled", "true")).lower() == "true"
        if scheduler_enabled:
            active = [d for d in devices if d.is_active]
        else:
            active = [d for d in devices if d.is_exception]

    semaphore = asyncio.Semaphore(max_concurrent)

    async def ping_with_semaphore(device: Device):
        async with semaphore:
            status, ms, error = await ping_one(device, timeout_ms, retries)
            log = PingLog(
                device_id=device.id,
                timestamp=datetime.utcnow(),
                status=status,
                response_ms=ms,
                error_msg=error,
            )
            session.add(log)
            device.status = DeviceStatus(status.value)
            device.last_response_ms = ms
            if status == PingStatus.online:
                device.last_seen = datetime.utcnow()
            device.updated_at = datetime.utcnow()
            logger.debug(f"Ping {device.ip}: {status.value} {ms}ms")
            return device, status

    results = await asyncio.gather(
        *[ping_with_semaphore(d) for d in active], return_exceptions=True
    )
    await session.commit()

    valid_results = [r for r in results if not isinstance(r, Exception)]
    await evaluate_alerts(session, valid_results)

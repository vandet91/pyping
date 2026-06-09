import pytest
from unittest.mock import AsyncMock, patch
from app.services.ping_service import _parse_ping_ms, ping_one
from app.models.device import Device, DeviceType, DeviceStatus
from app.models.ping_log import PingStatus


def test_parse_ping_ms_linux():
    output = "64 bytes from 8.8.8.8: icmp_seq=1 ttl=118 time=12.3 ms"
    assert _parse_ping_ms(output) == 12.3


def test_parse_ping_ms_windows():
    output = "Reply from 8.8.8.8: bytes=32 time=15ms TTL=118"
    assert _parse_ping_ms(output) == 15.0


def test_parse_ping_ms_none():
    assert _parse_ping_ms("Request timed out.") is None


@pytest.mark.asyncio
async def test_ping_one_online():
    device = Device(id=1, no=1, name="Test", ip="127.0.0.1", device_type=DeviceType.other,
                    status=DeviceStatus.unknown, is_active=True, is_exception=False)
    with patch("app.services.ping_service._icmp_ping", new=AsyncMock(return_value=(PingStatus.online, 1.5, None))):
        status, ms, err = await ping_one(device)
    assert status == PingStatus.online
    assert ms == 1.5
    assert err is None


@pytest.mark.asyncio
async def test_ping_one_offline():
    device = Device(id=2, no=2, name="Dead", ip="192.0.2.1", device_type=DeviceType.other,
                    status=DeviceStatus.unknown, is_active=True, is_exception=False)
    with patch("app.services.ping_service._icmp_ping", new=AsyncMock(return_value=(PingStatus.offline, None, "Host unreachable"))):
        status, ms, err = await ping_one(device)
    assert status == PingStatus.offline
    assert ms is None

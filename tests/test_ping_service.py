import pytest
from unittest.mock import Mock, patch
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
    with patch("app.services.ping_service._do_ping", new=Mock(return_value=(PingStatus.online, 1.5, None))):
        status, ms, err = await ping_one(device)
    assert status == PingStatus.online
    assert ms == 1.5
    assert err is None


@pytest.mark.asyncio
async def test_ping_one_offline():
    device = Device(id=2, no=2, name="Dead", ip="192.0.2.1", device_type=DeviceType.other,
                    status=DeviceStatus.unknown, is_active=True, is_exception=False)
    with patch("app.services.ping_service._do_ping", new=Mock(return_value=(PingStatus.offline, None, "Host unreachable"))):
        status, ms, err = await ping_one(device)
    assert status == PingStatus.offline
    assert ms is None


def test_windows_unreachable_reply_is_not_online():
    """ping.exe exits 0 when a router answers for a dead host."""
    from app.services.ping_service import _is_reply
    unreachable = "Reply from 192.168.1.5: Destination host unreachable.\n    Packets: Sent = 1, Received = 1, Lost = 0 (0% loss),"
    with patch("app.services.ping_service._IS_WINDOWS", True):
        assert _is_reply(0, unreachable) is False
        assert _is_reply(0, "Reply from 8.8.8.8: bytes=32 time<1ms TTL=118") is True
        assert _is_reply(0, "Reply from ::1: time<1ms") is True
        assert _is_reply(1, "Request timed out.") is False

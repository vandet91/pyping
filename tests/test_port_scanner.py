import pytest
from app.services.port_scanner import resolve_ports, PORT_PRESETS


def test_resolve_single_port():
    assert resolve_ports("80") == [80]


def test_resolve_range():
    assert resolve_ports("80-82") == [80, 81, 82]


def test_resolve_comma_list():
    assert resolve_ports("22,80,443") == [22, 80, 443]


def test_resolve_preset_web():
    assert resolve_ports("web") == PORT_PRESETS["web"]


def test_resolve_preset_db():
    assert resolve_ports("db") == PORT_PRESETS["db"]


def test_max_ports_limit():
    ports = resolve_ports("1-2000", max_ports=100)
    assert len(ports) == 100


@pytest.mark.asyncio
async def test_scan_localhost_port_closed():
    from app.services.port_scanner import scan_ports
    results = await scan_ports("127.0.0.1", "19999", timeout_s=0.5)
    assert len(results) == 1
    assert results[0]["port"] == 19999
    assert results[0]["state"] in ("closed", "filtered", "timeout")


def test_bad_port_specs_are_rejected():
    for spec in ("abc", "0", "70000", "100-50", "1-99999999"):
        with pytest.raises(ValueError):
            resolve_ports(spec)

import pytest
from app.services.import_service import parse_csv, parse_json, parse_yaml, _validate_row


@pytest.mark.asyncio
async def test_parse_csv_basic():
    csv = b"name,ip,device_type\nRouter-01,192.168.1.1,router\nSwitch-01,10.0.0.1,switch"
    rows = await parse_csv(csv)
    assert len(rows) == 2
    assert rows[0]["name"] == "Router-01"
    assert rows[0]["ip"] == "192.168.1.1"


@pytest.mark.asyncio
async def test_parse_json_list():
    import json
    data = json.dumps([{"name": "Server-01", "ip": "10.0.0.5"}]).encode()
    rows = await parse_json(data)
    assert rows[0]["name"] == "Server-01"


@pytest.mark.asyncio
async def test_parse_yaml_devices():
    import yaml
    data = yaml.dump({"devices": [{"name": "Cam-01", "ip": "192.168.2.10"}]}).encode()
    rows = await parse_yaml(data)
    assert rows[0]["name"] == "Cam-01"


def test_validate_row_valid():
    ok, msg = _validate_row({"name": "R1", "ip": "10.0.0.1"})
    assert ok is True


def test_validate_row_missing_name():
    ok, msg = _validate_row({"name": "", "ip": "10.0.0.1"})
    assert ok is False


def test_validate_row_bad_ip():
    ok, msg = _validate_row({"name": "R1", "ip": "999.999.999.999"})
    assert ok is False
    assert "Invalid IP" in msg

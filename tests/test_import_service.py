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


@pytest.mark.asyncio
async def test_exported_files_can_be_imported_again(session):
    from app.models.device import Device
    from app.services.export_service import export_csv, export_excel, export_json, export_yaml
    from app.services.import_service import import_devices
    from sqlalchemy import delete
    for ext, export in [("csv", export_csv), ("xlsx", export_excel), ("json", export_json), ("yaml", export_yaml)]:
        content = export([Device(no=1, name="Core", ip="10.0.0.1", device_type="access_point", location="HQ", status="online")])
        summary = await import_devices(content, f"devices.{ext}", False, session)
        assert (summary["imported"], summary["errors"]) == (1, []), ext
        await session.execute(delete(Device))


@pytest.mark.asyncio
async def test_import_reports_bad_rows(session):
    from app.services.import_service import import_devices
    csv = b"name,ip,type\nA,10.0.0.1,router\nB,10.0.0.2,Access Point\nC,10.0.0.3,toaster\nA,10.0.0.2,router\nShort"
    summary = await import_devices(csv, "x.csv", True, session)
    assert summary["imported"] == 2
    assert [e["row"] for e in summary["errors"]] == [3, 4, 5]
    with pytest.raises(ValueError):
        await import_devices(b"{not json", "x.json", False, session)

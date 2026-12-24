from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch
import pytest
from sqlalchemy import func, select
from app.models import AlertRule, AlertState, Device, Incident, MaintenanceWindow, PingLog, PingStatus
from app.services.ping_service import ping_and_record, run_ping_cycle

pytestmark = pytest.mark.asyncio
UP, DOWN = (PingStatus.online, 5.0, None), (PingStatus.offline, None, "Timeout")


async def add(session, *names, **extra):
    devices = [Device(no=i, name=n, ip=f"10.0.0.{i}", **extra) for i, n in enumerate(names, 1)]
    session.add_all(devices)
    await session.commit()
    return devices


async def ping(session, devices, result):
    """Ping with a faked result; returns the (kind, device name) alerts that were sent."""
    with patch("app.services.ping_service.ping_one", new=AsyncMock(return_value=result)), \
         patch("app.services.alert_service.send_notifications", new=AsyncMock()) as send:
        await ping_and_record(session, devices)
    return [(n.kind, n.name) for c in send.call_args_list for n in c.args[0]]


async def test_outage_opens_one_incident_and_recovery_closes_it(session):
    devices = await add(session, "A")
    for result in (UP, DOWN, DOWN, UP, DOWN):
        await ping(session, devices, result)
    incidents = (await session.execute(select(Incident).order_by(Incident.id))).scalars().all()
    assert [i.resolved_at is not None for i in incidents] == [True, False]
    assert incidents[0].cause == "Timeout"


async def test_cooldown_is_per_device(session):
    a, b = await add(session, "A", "B")
    session.add(AlertRule(trigger="device_down", telegram_chat_ids="1", channel="telegram", cooldown_minutes=60))
    await session.commit()
    assert await ping(session, [a], DOWN) == [("DOWN", "A")]
    assert await ping(session, [a, b], DOWN) == [("DOWN", "B")]
    state = await session.get(AlertState, (1, a.id))
    state.last_alerted_at -= timedelta(minutes=61)
    await session.commit()
    assert await ping(session, [a, b], DOWN) == [("DOWN", "A")]


async def test_consecutive_failures_recovery_and_slow_rules(session):
    devices = await add(session, "A")
    session.add_all([
        AlertRule(trigger="device_down", consecutive_failures=2, telegram_chat_ids="1", channel="telegram"),
        AlertRule(trigger="device_up", telegram_chat_ids="1", channel="telegram"),
        AlertRule(trigger="response_slow", threshold_ms=100, telegram_chat_ids="1", channel="telegram"),
    ])
    await session.commit()
    assert await ping(session, devices, DOWN) == []
    assert await ping(session, devices, DOWN) == [("DOWN", "A")]
    assert await ping(session, devices, UP) == [("UP", "A")]
    assert await ping(session, devices, (PingStatus.online, 250.0, None)) == [("SLOW", "A")]


async def test_maintenance_silences_alerts(session):
    a, b = await add(session, "A", "B")
    now = datetime.utcnow()
    window = MaintenanceWindow(device_id=a.id, starts_at=now, ends_at=now + timedelta(hours=1))
    session.add_all([AlertRule(trigger="device_down", telegram_chat_ids="1", channel="telegram"), window])
    await session.commit()
    assert await ping(session, [a, b], DOWN) == [("DOWN", "B")]
    window.ends_at = now
    await session.commit()
    assert await ping(session, [a, b], DOWN) == [("DOWN", "A")]


async def test_device_deleted_during_ping_is_skipped(session):
    from app.database import async_session_maker
    a, b = await add(session, "A", "B")

    async def delete_then_answer(device, *_):
        if device.name == "A":
            async with async_session_maker() as other:
                await other.delete(await other.get(Device, device.id))
                await other.commit()
        return UP

    with patch("app.services.ping_service.ping_one", new=delete_then_answer):
        results = await ping_and_record(session, [a, b])
    assert [r.device.name for r in results] == ["B"]


async def test_auto_ping_off_still_checks_always_ping_devices(session):
    from app.scheduler.tasks import set_enabled
    await add(session, "Normal")
    session.add(Device(no=9, name="Always", ip="10.0.0.9", is_exception=True))
    await session.commit()
    await set_enabled(False)
    with patch("app.services.ping_service.ping_one", new=AsyncMock(return_value=UP)):
        assert [r.device.name for r in await run_ping_cycle(session)] == ["Always"]
        assert len(await run_ping_cycle(session, force=True)) == 2


async def test_log_retention(session):
    from app.models import AppSetting
    from app.scheduler.tasks import clean_old_logs
    (a,) = await add(session, "A")
    now = datetime.utcnow()
    session.add_all([PingLog(device_id=a.id, status="online", timestamp=now - timedelta(days=d)) for d in (0, 5, 40)])
    await session.commit()
    assert await clean_old_logs() == 0  # off by default
    (await session.get(AppSetting, "log_retention_days")).value = "30"
    await session.commit()
    assert await clean_old_logs() == 1


async def test_reports(session, admin):
    a, b, idle = await add(session, "A", "B", "Idle")
    now = datetime.utcnow()
    session.add_all([PingLog(device_id=a.id, status="online", response_ms=10, timestamp=now) for _ in range(3)])
    session.add_all([PingLog(device_id=b.id, status=s, response_ms=20 if s == "online" else None, timestamp=now) for s in ("online", "offline")])
    session.add(Incident(device_id=b.id, started_at=now - timedelta(days=9), resolved_at=now - timedelta(days=6)))
    await session.commit()

    rows = (await admin.get("/api/v1/reports/uptime?days=7")).json()["data"]
    assert [(r["name"], r["uptime"], r["outages"]) for r in rows] == [("B", 50.0, 1), ("A", 100.0, 0), ("Idle", None, 0)]
    assert rows[0]["downtime_seconds"] == pytest.approx(86400, abs=5)  # only the part inside the 7 days
    assert "B,10.0.0.2" in (await admin.get("/api/v1/reports/uptime?format=csv")).text

    stats = (await admin.get("/api/v1/dashboard/stats")).json()["data"]
    assert stats["uptime_24h"] == 80.0 and len(stats["history_24h"]) == 48
    assert stats["history_24h"][-1] | {"ts": ""} == {"ts": "", "avg_ms": 12.5, "online": 4, "offline": 1, "total": 5}
    assert (await admin.get(f"/api/v1/devices/{b.id}/uptime")).json()["data"]["week"] == 50.0


async def test_incident_and_maintenance_api(session, admin):
    (a,) = await add(session, "A")
    await ping(session, [a], DOWN)
    listed = (await admin.get("/api/v1/incidents?state=open")).json()
    assert listed["pagination"]["total"] == 1
    assert (await admin.post(f"/api/v1/incidents/{listed['data'][0]['id']}/acknowledge", json={"note": "cable"})).status_code == 200
    assert (await admin.get("/api/v1/incidents")).json()["data"][0]["acknowledged_by"] == "admin@example.com"

    made = (await admin.post("/api/v1/maintenance", json={"device_id": a.id, "minutes": 30})).json()["data"]
    assert (await admin.get("/api/v1/maintenance")).json()["data"][0]["device_name"] == "A"
    assert (await admin.delete(f"/api/v1/maintenance/{made['id']}")).status_code == 200
    assert (await admin.get("/api/v1/maintenance")).json()["data"] == []
    assert (await admin.post("/api/v1/maintenance", json={"minutes": 0})).status_code == 422

    assert (await admin.delete(f"/api/v1/devices/{a.id}")).status_code == 200
    for model in (Incident, PingLog, MaintenanceWindow):
        assert (await session.execute(select(func.count()).select_from(model))).scalar_one() == 0


async def test_discovery(session, admin):
    await add(session, "Known")
    async def answer(ip, **_):
        return UP if ip in ("10.0.0.1", "10.0.0.2") else DOWN
    with patch("app.services.discovery_service.ping_ip", new=answer), \
         patch("app.services.discovery_service._hostname", new=AsyncMock(return_value=None)):
        found = (await admin.post("/api/v1/discovery/scan", json={"cidr": "10.0.0.0/29"})).json()["data"]
    assert [(f["ip"], f["known_as"]) for f in found] == [("10.0.0.1", "Known"), ("10.0.0.2", None)]
    for bad in ("8.8.8.0/24", "10.0.0.0/8", "nope", "fe80::/120"):
        assert (await admin.post("/api/v1/discovery/scan", json={"cidr": bad})).status_code == 400
    r = await admin.post("/api/v1/discovery/add", json={"devices": [{"name": "New", "ip": "10.0.0.2"}, {"name": "Dup", "ip": "10.0.0.1"}]})
    assert r.json()["data"] == {"added": 1, "skipped": ["Dup (10.0.0.1)"]}


async def test_settings_registration_and_roles(admin):
    assert (await admin.put("/api/v1/settings/ping_interval_seconds", json={"value": "abc"})).status_code == 400
    assert (await admin.put("/api/v1/settings/ping_interval_seconds", json={"value": "1"})).status_code == 400
    assert (await admin.put("/api/v1/settings/ping_timeout_ms", json={"value": "500"})).status_code == 200
    me = (await admin.get("/api/v1/users/me")).json()
    assert me["role"] == "admin"
    assert (await admin.put(f"/api/v1/users-admin/{me['id']}/role", json={"role": "viewer"})).status_code == 400

    await admin.put("/api/v1/settings/allow_registration", json={"value": "false"})
    new = {"email": "new@example.com", "password": "test-password"}
    token = admin.headers.pop("Authorization")
    assert (await admin.post("/api/v1/auth/register", json=new)).status_code == 403
    admin.headers["Authorization"] = token
    assert (await admin.post("/api/v1/auth/register", json=new)).status_code == 201

    r = await admin.post("/api/v1/auth/jwt/login", data={"username": new["email"], "password": new["password"]})
    admin.headers["Authorization"] = "Bearer " + r.json()["access_token"]
    assert (await admin.get("/api/v1/dashboard/stats")).status_code == 200
    for path in ("/api/v1/discovery/scan", "/api/v1/maintenance", "/api/v1/scheduler/pause"):
        assert (await admin.post(path, json={"cidr": "10.0.0.0/30", "minutes": 5})).status_code == 403


async def test_update_to_existing_name_is_refused(session, admin):
    a, b = await add(session, "A", "B")
    assert (await admin.put(f"/api/v1/devices/{b.id}", json={"name": "A"})).status_code == 400
    assert (await admin.put(f"/api/v1/devices/{b.id}", json={"name": "B2"})).status_code == 200


async def test_log_filter_accepts_utc_times(session, admin):
    (a,) = await add(session, "A")
    session.add(PingLog(device_id=a.id, status="online", timestamp=datetime(2026, 1, 1, 12)))
    await session.commit()
    for query, total in (("2026-01-01T11:00:00Z", 1), ("2026-01-01T13:00:00Z", 0), ("2026-01-01T18:30:00%2B07:00", 1)):
        r = await admin.get(f"/api/v1/logs?date_from={query}")
        assert r.json()["pagination"]["total"] == total


async def test_every_page_renders(client):
    for path in ("/", "/devices", "/devices/new", "/devices/1", "/devices/1/edit", "/discover", "/ping", "/logs", "/incidents",
                 "/alerts", "/reports", "/import-export", "/users", "/settings", "/login", "/register", "/static/js/app.js", "/static/css/app.css"):
        assert (await client.get(path)).status_code == 200, path


async def test_telegram_mute_and_guard(session):
    from types import SimpleNamespace as NS
    from app.telegram.bot import _auth_guard
    from app.telegram.handlers.alerts import handle_mute
    await add(session, "Main Router")
    message = NS(reply_text=AsyncMock())
    update = NS(message=message, effective_message=message, effective_user=NS(id=7), callback_query=None)
    await handle_mute(update, NS(args=["Main", "Router", "15"]))
    assert (await session.execute(select(MaintenanceWindow.created_by))).scalars().all() == ["telegram:7"]

    handler, button = AsyncMock(), NS(answer=AsyncMock())
    press = NS(message=None, effective_message=None, effective_user=NS(id=8), callback_query=button)
    with patch("app.telegram.bot.settings", NS(allowed_telegram_ids=[7])):
        await _auth_guard(handler)(press, None)
        handler.assert_not_called()
        button.answer.assert_awaited_once()

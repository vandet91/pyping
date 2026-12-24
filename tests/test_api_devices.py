import pytest
from unittest.mock import patch, AsyncMock
from app.auth.dependencies import require_admin, require_viewer
from app.models.user import User, UserRole
import uuid

MOCK_USER = User(id=uuid.uuid4(), email="admin@test.com", hashed_password="x", is_active=True,
                 is_superuser=True, is_verified=True, role=UserRole.admin)


def override_admin():
    return MOCK_USER


def override_viewer():
    return MOCK_USER


@pytest.mark.asyncio
async def test_list_devices_empty(client):
    from app.main import app
    app.dependency_overrides[require_viewer] = override_viewer
    app.dependency_overrides[require_admin] = override_admin
    r = await client.get("/api/v1/devices")
    assert r.status_code == 200
    data = r.json()
    assert data["success"] is True
    assert isinstance(data["data"], list)


@pytest.mark.asyncio
async def test_create_device(client):
    from app.main import app
    app.dependency_overrides[require_admin] = override_admin
    app.dependency_overrides[require_viewer] = override_viewer
    payload = {"name": "TestRouter", "ip": "192.168.99.1", "device_type": "router"}
    r = await client.post("/api/v1/devices", json=payload)
    assert r.status_code == 200
    data = r.json()
    assert data["success"] is True
    assert data["data"]["name"] == "TestRouter"


@pytest.mark.asyncio
async def test_create_device_invalid_ip(client):
    from app.main import app
    app.dependency_overrides[require_admin] = override_admin
    payload = {"name": "Bad", "ip": "not-an-ip"}
    r = await client.post("/api/v1/devices", json=payload)
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_get_device(client):
    from app.main import app
    app.dependency_overrides[require_admin] = override_admin
    app.dependency_overrides[require_viewer] = override_viewer
    create = await client.post("/api/v1/devices", json={"name": "GetMe", "ip": "10.0.1.1"})
    dev_id = create.json()["data"]["id"]
    r = await client.get(f"/api/v1/devices/{dev_id}")
    assert r.status_code == 200
    assert r.json()["data"]["ip"] == "10.0.1.1"


@pytest.mark.asyncio
async def test_delete_device(client):
    from app.main import app
    app.dependency_overrides[require_admin] = override_admin
    app.dependency_overrides[require_viewer] = override_viewer
    create = await client.post("/api/v1/devices", json={"name": "DeleteMe", "ip": "10.0.2.2"})
    dev_id = create.json()["data"]["id"]
    r = await client.delete(f"/api/v1/devices/{dev_id}")
    assert r.status_code == 200
    assert r.json()["success"] is True


@pytest.mark.asyncio
async def test_manual_ping(client):
    from app.main import app
    app.dependency_overrides[require_admin] = override_admin
    app.dependency_overrides[require_viewer] = override_viewer
    create = await client.post("/api/v1/devices", json={"name": "PingMe", "ip": "10.0.3.3"})
    dev_id = create.json()["data"]["id"]
    from app.models.ping_log import PingStatus
    with patch("app.services.ping_service.ping_one", new=AsyncMock(return_value=(PingStatus.online, 2.5, None))):
        r = await client.post(f"/api/v1/devices/{dev_id}/ping")
    assert r.status_code == 200
    assert r.json()["data"]["status"] == "online"

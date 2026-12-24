import os
import tempfile

# Set before the app is imported, so tests can never touch the real database or start the real bot.
_db_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + os.path.join(_db_dir.name, "test.db").replace("\\", "/")
os.environ["TELEGRAM_BOT_TOKEN"] = ""

import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import Base, async_session_maker, create_db_and_tables, engine
from app.main import app, _seed_settings


@pytest_asyncio.fixture(autouse=True)
async def setup_db():
    await create_db_and_tables()
    await _seed_settings()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def session() -> AsyncSession:
    async with async_session_maker() as s:
        yield s


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def admin(client):
    """A client signed in as the first user, who becomes admin."""
    account = {"email": "admin@example.com", "password": "test-password"}
    assert (await client.post("/api/v1/auth/register", json=account)).status_code == 201
    r = await client.post("/api/v1/auth/jwt/login", data={"username": account["email"], "password": account["password"]})
    client.headers["Authorization"] = "Bearer " + r.json()["access_token"]
    return client

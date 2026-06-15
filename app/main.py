import logging
import logging.handlers
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from sqlalchemy import select

from app.config import settings
from app.database import create_db_and_tables, async_session_maker

_log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
os.makedirs(_log_dir, exist_ok=True)
_handler = logging.handlers.RotatingFileHandler(
    os.path.join(_log_dir, "pyping.log"), maxBytes=10 * 1024 * 1024, backupCount=5
)
_handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s"))
logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL, logging.INFO), handlers=[_handler, logging.StreamHandler()])
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await create_db_and_tables()
    await _seed_settings()
    from app.scheduler.tasks import start_scheduler
    from app.models.setting import AppSetting
    async with async_session_maker() as session:
        r = await session.execute(select(AppSetting).where(AppSetting.key == "scheduler_enabled"))
        s = r.scalar_one_or_none()
        enabled = s.value.lower() == "true" if s else True
        r2 = await session.execute(select(AppSetting).where(AppSetting.key == "ping_interval_seconds"))
        s2 = r2.scalar_one_or_none()
        interval = int(s2.value) if s2 else 60
    if enabled:
        await start_scheduler(interval)
    from app.telegram.bot import start_bot
    await start_bot()
    logger.info("PyPing started")
    yield
    from app.scheduler.tasks import stop_scheduler
    from app.telegram.bot import stop_bot
    await stop_scheduler()
    await stop_bot()
    logger.info("PyPing stopped")


async def _seed_settings():
    from app.models.setting import AppSetting, DEFAULT_SETTINGS
    async with async_session_maker() as session:
        for s in DEFAULT_SETTINGS:
            existing = await session.get(AppSetting, s["key"])
            if not existing:
                session.add(AppSetting(**s))
        await session.commit()


limiter = Limiter(key_func=get_remote_address)

app = FastAPI(title=settings.APP_NAME, version="1.0.0", lifespan=lifespan, docs_url="/api/docs", redoc_url="/api/redoc")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.APP_BASE_URL],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API routers
from app.routers import devices, ping_logs, alerts, settings as settings_router, import_export, dashboard, scheduler, users_admin
from app.auth.users import fastapi_users, auth_backend, current_active_user
from fastapi import Depends
from app.auth.google_sso import google_oauth_client
from fastapi_users import schemas as fu_schemas

api = FastAPI(title="PyPing API")


class UserRead(fu_schemas.BaseUser[__import__("uuid").UUID]):
    role: str = "viewer"
    full_name: str | None = None

    model_config = {"from_attributes": True}


class UserCreate(fu_schemas.BaseUserCreate):
    pass


class UserUpdate(fu_schemas.BaseUserUpdate):
    full_name: str | None = None


app.include_router(fastapi_users.get_auth_router(auth_backend), prefix="/api/v1/auth/jwt", tags=["auth"])
app.include_router(fastapi_users.get_register_router(UserRead, UserCreate), prefix="/api/v1/auth", tags=["auth"])
app.include_router(fastapi_users.get_reset_password_router(), prefix="/api/v1/auth", tags=["auth"])
app.include_router(fastapi_users.get_verify_router(UserRead), prefix="/api/v1/auth", tags=["auth"])
app.include_router(fastapi_users.get_users_router(UserRead, UserUpdate), prefix="/api/v1/users", tags=["users"])

if settings.GOOGLE_CLIENT_ID:
    app.include_router(
        fastapi_users.get_oauth_router(google_oauth_client, auth_backend, settings.SECRET_KEY),
        prefix="/api/v1/auth/google",
        tags=["auth"],
    )

app.include_router(devices.router, prefix="/api/v1")
app.include_router(ping_logs.router, prefix="/api/v1")
app.include_router(alerts.router, prefix="/api/v1")
app.include_router(settings_router.router, prefix="/api/v1")
app.include_router(import_export.router, prefix="/api/v1")
app.include_router(dashboard.router, prefix="/api/v1")
app.include_router(scheduler.router, prefix="/api/v1")
app.include_router(users_admin.router, prefix="/api/v1")

# Static files
_static_dir = os.path.join(os.path.dirname(__file__), "static")
os.makedirs(os.path.join(_static_dir, "uploads"), exist_ok=True)
app.mount("/static", StaticFiles(directory=_static_dir), name="static")

# Web UI
templates = Jinja2Templates(directory=os.path.join(os.path.dirname(__file__), "templates"))


@app.get("/health")
async def health():
    return {"status": "ok", "app": settings.APP_NAME}


@app.get("/api/v1/debug/me")
async def debug_me(user=Depends(current_active_user)):
    """Temporary: shows raw role value to debug permission issues."""
    return {
        "id": str(user.id),
        "email": user.email,
        "role_raw": repr(user.role),
        "role_type": type(user.role).__name__,
        "is_superuser": user.is_superuser,
        "is_active": user.is_active,
    }


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("dashboard.html", {"request": request, "app_name": settings.APP_NAME})


@app.get("/devices", response_class=HTMLResponse)
async def devices_page(request: Request):
    return templates.TemplateResponse("devices/list.html", {"request": request, "app_name": settings.APP_NAME})


@app.get("/devices/new", response_class=HTMLResponse)
async def new_device_page(request: Request):
    return templates.TemplateResponse("devices/form.html", {"request": request, "app_name": settings.APP_NAME, "device": None})


@app.get("/devices/{device_id}", response_class=HTMLResponse)
async def device_detail_page(request: Request, device_id: int):
    return templates.TemplateResponse("devices/detail.html", {"request": request, "app_name": settings.APP_NAME, "device_id": device_id})


@app.get("/devices/{device_id}/edit", response_class=HTMLResponse)
async def edit_device_page(request: Request, device_id: int):
    return templates.TemplateResponse("devices/form.html", {"request": request, "app_name": settings.APP_NAME, "device_id": device_id})


@app.get("/logs", response_class=HTMLResponse)
async def logs_page(request: Request):
    return templates.TemplateResponse("logs/list.html", {"request": request, "app_name": settings.APP_NAME})


@app.get("/alerts", response_class=HTMLResponse)
async def alerts_page(request: Request):
    return templates.TemplateResponse("alerts/list.html", {"request": request, "app_name": settings.APP_NAME})


@app.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request):
    return templates.TemplateResponse("settings/index.html", {"request": request, "app_name": settings.APP_NAME})


@app.get("/import-export", response_class=HTMLResponse)
async def import_export_page(request: Request):
    return templates.TemplateResponse("import_export.html", {"request": request, "app_name": settings.APP_NAME})


@app.get("/users", response_class=HTMLResponse)
async def users_page(request: Request):
    return templates.TemplateResponse("users.html", {"request": request, "app_name": settings.APP_NAME})


@app.get("/ping", response_class=HTMLResponse)
async def ping_center_page(request: Request):
    return templates.TemplateResponse("ping.html", {"request": request, "app_name": settings.APP_NAME})


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("auth/login.html", {"request": request, "app_name": settings.APP_NAME,
                                                            "google_enabled": bool(settings.GOOGLE_CLIENT_ID)})


@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse("auth/register.html", {"request": request, "app_name": settings.APP_NAME})

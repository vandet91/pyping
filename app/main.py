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
from app.utils.logs import RedactingFormatter, redact_existing_handlers
from app.database import create_db_and_tables, async_session_maker, get_async_session

_log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
os.makedirs(_log_dir, exist_ok=True)
_handler = logging.handlers.RotatingFileHandler(
    os.path.join(_log_dir, "pyping.log"), maxBytes=10 * 1024 * 1024, backupCount=5
)
_console = logging.StreamHandler()
for _h in (_handler, _console):
    _h.setFormatter(RedactingFormatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s"))
logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL, logging.INFO), handlers=[_handler, _console])
redact_existing_handlers("uvicorn", "uvicorn.access")  # they print startup crashes themselves
logging.getLogger("httpx").setLevel(logging.WARNING)  # otherwise one line per Telegram poll, every 10 seconds
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await create_db_and_tables()
    await _seed_settings()
    if settings.SECRET_KEY.startswith("change-this"):
        logger.warning("SECRET_KEY is still the default value: anyone can forge a login. Set your own in .env.")
    from app.scheduler.tasks import start_scheduler
    from app.models.setting import AppSetting
    async with async_session_maker() as session:
        r2 = await session.execute(select(AppSetting).where(AppSetting.key == "ping_interval_seconds"))
        s2 = r2.scalar_one_or_none()
        interval = int(s2.value) if s2 else 60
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

app = FastAPI(title=settings.APP_NAME, version="2.0.0", lifespan=lifespan, docs_url="/api/docs", redoc_url="/api/redoc")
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
from app.routers import devices, ping_logs, alerts, settings as settings_router, import_export, dashboard, scheduler, users_admin, incidents, reports, discovery
from app.auth.users import fastapi_users, auth_backend
from fastapi import Depends, HTTPException
from app.auth.google_sso import google_oauth_client
from fastapi_users import schemas as fu_schemas


async def registration_allowed(
    session=Depends(get_async_session),
    user=Depends(fastapi_users.current_user(active=True, optional=True)),
):
    """Open to everyone while allow_registration is on; otherwise only admins and the very first user."""
    from app.auth.dependencies import _role_str
    from app.models.user import User
    from app.services.ping_service import get_setting
    if user and (user.is_superuser or _role_str(user.role) == "admin"):
        return
    if await get_setting(session, "allow_registration", "true") == "true":
        return
    if (await session.execute(select(User.id).limit(1))).first() is None:
        return
    raise HTTPException(403, "Registration is closed. Ask an admin for an account.")


class UserRead(fu_schemas.BaseUser[__import__("uuid").UUID]):
    role: str = "viewer"
    full_name: str | None = None

    model_config = {"from_attributes": True}


class UserCreate(fu_schemas.BaseUserCreate):
    pass


class UserUpdate(fu_schemas.BaseUserUpdate):
    full_name: str | None = None


app.include_router(fastapi_users.get_auth_router(auth_backend), prefix="/api/v1/auth/jwt", tags=["auth"])
app.include_router(fastapi_users.get_register_router(UserRead, UserCreate), prefix="/api/v1/auth", tags=["auth"],
                   dependencies=[Depends(registration_allowed)])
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
app.include_router(incidents.router, prefix="/api/v1")
app.include_router(reports.router, prefix="/api/v1")
app.include_router(discovery.router, prefix="/api/v1")

app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")

# Web UI
templates = Jinja2Templates(directory=os.path.join(os.path.dirname(__file__), "templates"))


@app.get("/health")
async def health():
    return {"status": "ok", "app": settings.APP_NAME}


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


@app.get("/incidents", response_class=HTMLResponse)
async def incidents_page(request: Request):
    return templates.TemplateResponse("incidents.html", {"request": request, "app_name": settings.APP_NAME})


@app.get("/reports", response_class=HTMLResponse)
async def reports_page(request: Request):
    return templates.TemplateResponse("reports.html", {"request": request, "app_name": settings.APP_NAME})


@app.get("/discover", response_class=HTMLResponse)
async def discover_page(request: Request):
    return templates.TemplateResponse("discover.html", {"request": request, "app_name": settings.APP_NAME})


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

import os
import shutil
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_async_session
from app.models.setting import AppSetting
from app.schemas.setting import SettingRead, SettingUpdate
from app.auth.dependencies import require_admin, require_viewer
from app.utils.response import ok

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=dict)
async def list_settings(session: AsyncSession = Depends(get_async_session), user=Depends(require_viewer)):
    result = await session.execute(select(AppSetting).order_by(AppSetting.key))
    settings = result.scalars().all()
    return ok([SettingRead.model_validate(s) for s in settings])


@router.put("/{key}", response_model=dict)
async def update_setting(key: str, data: SettingUpdate, session: AsyncSession = Depends(get_async_session), user=Depends(require_admin)):
    setting = await session.get(AppSetting, key)
    if not setting:
        raise HTTPException(404, "Setting not found")
    setting.value = data.value
    await session.commit()

    if key == "ping_interval_seconds":
        from app.scheduler.tasks import reschedule
        try:
            reschedule(int(data.value))
        except Exception:
            pass

    return ok(SettingRead.model_validate(setting), "Setting updated")


_UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static", "uploads")
_ALLOWED_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}


@router.post("/logo", response_model=dict)
async def upload_logo(file: UploadFile = File(...), user=Depends(require_admin)):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in _ALLOWED_EXTS:
        raise HTTPException(400, f"Unsupported file type: {ext}")
    dest = os.path.join(_UPLOAD_DIR, f"logo{ext}")
    # Remove old logo files with any extension
    for old in os.listdir(_UPLOAD_DIR):
        if old.startswith("logo"):
            os.remove(os.path.join(_UPLOAD_DIR, old))
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)
    return ok({"url": f"/static/uploads/logo{ext}"}, "Logo uploaded")


@router.delete("/logo", response_model=dict)
async def delete_logo(user=Depends(require_admin)):
    for old in os.listdir(_UPLOAD_DIR):
        if old.startswith("logo"):
            os.remove(os.path.join(_UPLOAD_DIR, old))
    return ok(None, "Logo removed")


@router.get("/logo", response_model=dict)
async def get_logo():
    for f in os.listdir(_UPLOAD_DIR):
        if f.startswith("logo"):
            return ok({"url": f"/static/uploads/{f}"})
    return ok({"url": None})


@router.post("/test-smtp", response_model=dict)
async def test_smtp(user=Depends(require_admin)):
    from app.services.email_service import test_smtp as _test
    ok_result = await _test()
    return ok(ok_result, "SMTP OK" if ok_result else "SMTP failed")


@router.post("/test-telegram", response_model=dict)
async def test_telegram(chat_id: str = Query(...), user=Depends(require_admin)):
    from app.services.telegram_service import test_telegram as _test
    ok_result = await _test(chat_id)
    return ok(ok_result, "Telegram OK" if ok_result else "Telegram failed")

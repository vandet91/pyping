from fastapi import APIRouter, Depends, HTTPException, Query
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

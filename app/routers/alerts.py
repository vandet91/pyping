from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_async_session
from app.models.alert_rule import AlertRule
from app.schemas.alert_rule import AlertRuleCreate, AlertRuleRead, AlertRuleUpdate
from app.auth.dependencies import require_admin, require_viewer
from app.utils.response import ok

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("", response_model=dict)
async def list_alerts(session: AsyncSession = Depends(get_async_session), user=Depends(require_viewer)):
    result = await session.execute(select(AlertRule).order_by(AlertRule.id))
    rules = result.scalars().all()
    return ok([AlertRuleRead.model_validate(r) for r in rules])


@router.post("", response_model=dict)
async def create_alert(data: AlertRuleCreate, session: AsyncSession = Depends(get_async_session), user=Depends(require_admin)):
    rule = AlertRule(**data.model_dump())
    session.add(rule)
    await session.commit()
    await session.refresh(rule)
    return ok(AlertRuleRead.model_validate(rule), "Alert rule created")


@router.put("/{rule_id}", response_model=dict)
async def update_alert(rule_id: int, data: AlertRuleUpdate, session: AsyncSession = Depends(get_async_session), user=Depends(require_admin)):
    rule = await session.get(AlertRule, rule_id)
    if not rule:
        raise HTTPException(404, "Alert rule not found")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(rule, k, v)
    await session.commit()
    await session.refresh(rule)
    return ok(AlertRuleRead.model_validate(rule), "Alert rule updated")


@router.delete("/{rule_id}", response_model=dict)
async def delete_alert(rule_id: int, session: AsyncSession = Depends(get_async_session), user=Depends(require_admin)):
    rule = await session.get(AlertRule, rule_id)
    if not rule:
        raise HTTPException(404, "Alert rule not found")
    await session.delete(rule)
    await session.commit()
    return ok(message="Alert rule deleted")

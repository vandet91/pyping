import logging
from datetime import datetime, timedelta
from html import escape
from typing import Iterable, NamedTuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.ping_log import PingLog, PingStatus
from app.models.alert_rule import AlertRule, AlertTrigger, AlertChannel
from app.models.incident import AlertState, MaintenanceWindow

logger = logging.getLogger(__name__)


class Notification(NamedTuple):
    kind: str  # DOWN / UP / SLOW
    emails: list[str]
    chat_ids: list[str]
    name: str
    ip: str
    location: str
    timestamp: str
    response_ms: float | None
    threshold_ms: int | None


def _split(value: str | None) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


async def silenced_device_ids(session: AsyncSession, now: datetime | None = None) -> set[int | None]:
    """Device ids under maintenance right now. Contains None when all devices are."""
    now = now or datetime.utcnow()
    result = await session.execute(
        select(MaintenanceWindow.device_id).where(MaintenanceWindow.starts_at <= now, MaintenanceWindow.ends_at > now)
    )
    return set(result.scalars().all())


async def _recent_statuses(session: AsyncSession, device_id: int, limit: int) -> list[PingStatus]:
    result = await session.execute(
        select(PingLog.status)
        .where(PingLog.device_id == device_id)
        .order_by(PingLog.timestamp.desc(), PingLog.id.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def _should_fire(session: AsyncSession, rule: AlertRule, r) -> str | None:
    if rule.trigger == AlertTrigger.device_down and r.status == PingStatus.offline:
        needed = max(1, rule.consecutive_failures or 1)
        recent = await _recent_statuses(session, r.device.id, needed)
        if len(recent) >= needed and all(s == PingStatus.offline for s in recent):
            return "DOWN"
    elif rule.trigger == AlertTrigger.device_up and r.status == PingStatus.online:
        recent = await _recent_statuses(session, r.device.id, 2)
        if len(recent) == 2 and recent[1] == PingStatus.offline:
            return "UP"
    elif rule.trigger == AlertTrigger.response_slow and r.status == PingStatus.online:
        if rule.threshold_ms and r.response_ms is not None and r.response_ms > rule.threshold_ms:
            return "SLOW"
    return None


async def collect_alerts(session: AsyncSession, results: Iterable) -> list[Notification]:
    """Decide which alerts these ping results trigger, and remember that they fired."""
    results = list(results)
    rules = (await session.execute(select(AlertRule).where(AlertRule.is_active == True))).scalars().all()
    if not rules or not results:
        return []

    now = datetime.utcnow()
    silenced = await silenced_device_ids(session, now)
    if None in silenced:
        return []

    states = {
        (s.rule_id, s.device_id): s
        for s in (await session.execute(select(AlertState))).scalars()
    }
    notifications = []
    for rule in rules:
        for r in results:
            device = r.device
            if (rule.device_id and rule.device_id != device.id) or device.id in silenced:
                continue
            state = states.get((rule.id, device.id))
            if state and now - state.last_alerted_at < timedelta(minutes=rule.cooldown_minutes):
                continue
            kind = await _should_fire(session, rule, r)
            if not kind:
                continue

            if state:
                state.last_alerted_at = now
            else:
                session.add(AlertState(rule_id=rule.id, device_id=device.id, last_alerted_at=now))
            rule.last_alerted_at = now
            notifications.append(Notification(
                kind=kind,
                emails=_split(rule.email_recipients) if rule.channel in (AlertChannel.email, AlertChannel.both) else [],
                chat_ids=_split(rule.telegram_chat_ids) if rule.channel in (AlertChannel.telegram, AlertChannel.both) else [],
                name=device.name, ip=device.ip, location=device.location or "",
                timestamp=now.strftime("%Y-%m-%d %H:%M:%S UTC"),
                response_ms=r.response_ms, threshold_ms=rule.threshold_ms,
            ))
            logger.info(f"Alert fired: rule {rule.id} device {device.name} {kind}")
    await session.commit()
    return notifications


def _telegram_text(n: Notification) -> str:
    who = f"{escape(n.name)} ({escape(n.ip)})"
    if n.kind == "DOWN":
        return f"🔴 <b>DEVICE DOWN</b>\n{who}\nLocation: {escape(n.location) or 'N/A'}\nTime: {n.timestamp}"
    ms = f"{n.response_ms:.0f}ms" if n.response_ms is not None else "N/A"
    if n.kind == "UP":
        return f"🟢 <b>DEVICE UP</b>\n{who}\nResponse: {ms}\nTime: {n.timestamp}"
    return f"🟡 <b>SLOW RESPONSE</b>\n{who}\n{ms} &gt; {n.threshold_ms}ms"


async def send_notifications(notifications: Iterable[Notification]) -> None:
    from app.services.email_service import send_alert_down, send_alert_up, send_email
    from app.services.telegram_service import send_telegram_message

    for n in notifications:
        if n.emails:
            if n.kind == "DOWN":
                await send_alert_down(n.emails, n.name, n.ip, n.location, n.timestamp)
            elif n.kind == "UP":
                await send_alert_up(n.emails, n.name, n.ip, n.location, n.timestamp, n.response_ms)
            else:
                await send_email(n.emails, f"[PyPing] Device SLOW: {n.name}",
                                 f"<p>{escape(n.name)} ({n.ip}) response: {n.response_ms:.0f}ms &gt; {n.threshold_ms}ms</p>")
        if n.chat_ids:
            await send_telegram_message(n.chat_ids, _telegram_text(n))

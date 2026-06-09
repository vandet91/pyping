import logging
from datetime import datetime, timedelta
from typing import List, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.device import Device
from app.models.ping_log import PingStatus
from app.models.alert_rule import AlertRule, AlertTrigger, AlertChannel

logger = logging.getLogger(__name__)


async def evaluate_alerts(session: AsyncSession, results: List[Tuple[Device, PingStatus]]) -> None:
    from app.services.email_service import send_alert_down, send_alert_up
    from app.services.telegram_service import send_telegram_message

    result = await session.execute(select(AlertRule).where(AlertRule.is_active == True))
    rules = result.scalars().all()

    status_map = {d.id: s for d, s in results}

    for rule in rules:
        device_ids = [rule.device_id] if rule.device_id else [d.id for d, _ in results]

        for device_id in device_ids:
            device = next((d for d, _ in results if d.id == device_id), None)
            if not device:
                continue
            status = status_map.get(device_id)
            if status is None:
                continue

            now = datetime.utcnow()
            if rule.last_alerted_at and (now - rule.last_alerted_at) < timedelta(minutes=rule.cooldown_minutes):
                continue

            should_fire = False
            subject_suffix = ""

            if rule.trigger == AlertTrigger.device_down:
                if status == PingStatus.offline:
                    from sqlalchemy import desc
                    from app.models.ping_log import PingLog
                    logs_result = await session.execute(
                        select(PingLog)
                        .where(PingLog.device_id == device_id)
                        .order_by(desc(PingLog.timestamp))
                        .limit(rule.consecutive_failures)
                    )
                    recent_logs = logs_result.scalars().all()
                    if len(recent_logs) >= rule.consecutive_failures and all(
                        l.status == PingStatus.offline for l in recent_logs
                    ):
                        should_fire = True
                        subject_suffix = "DOWN"

            elif rule.trigger == AlertTrigger.device_up:
                if status == PingStatus.online and (device.status.value if hasattr(device.status, "value") else device.status) == "online":
                    from sqlalchemy import desc
                    from app.models.ping_log import PingLog
                    logs_result = await session.execute(
                        select(PingLog)
                        .where(PingLog.device_id == device_id)
                        .order_by(desc(PingLog.timestamp))
                        .limit(2)
                    )
                    recent_logs = logs_result.scalars().all()
                    if len(recent_logs) >= 2 and recent_logs[1].status == PingStatus.offline:
                        should_fire = True
                        subject_suffix = "UP"

            elif rule.trigger == AlertTrigger.response_slow:
                if status == PingStatus.online and device.last_response_ms is not None:
                    if rule.threshold_ms and device.last_response_ms > rule.threshold_ms:
                        should_fire = True
                        subject_suffix = "SLOW"

            if not should_fire:
                continue

            rule.last_alerted_at = now
            ts = now.strftime("%Y-%m-%d %H:%M:%S UTC")
            emails = [e.strip() for e in rule.email_recipients.split(",") if e.strip()]
            tg_ids = [t.strip() for t in rule.telegram_chat_ids.split(",") if t.strip()]

            if rule.channel in (AlertChannel.email, AlertChannel.both):
                if subject_suffix == "DOWN":
                    await send_alert_down(emails, device.name, device.ip, device.location or "", ts)
                elif subject_suffix == "UP":
                    await send_alert_up(emails, device.name, device.ip, device.location or "", ts, device.last_response_ms)
                else:
                    from app.services.email_service import send_email
                    await send_email(emails, f"[PyPing] Device SLOW: {device.name}",
                                     f"<p>{device.name} ({device.ip}) response: {device.last_response_ms:.0f}ms > {rule.threshold_ms}ms</p>")

            if rule.channel in (AlertChannel.telegram, AlertChannel.both):
                if subject_suffix == "DOWN":
                    msg = f"🔴 <b>DEVICE DOWN</b>\n{device.name} ({device.ip})\nLocation: {device.location or 'N/A'}\nTime: {ts}"
                elif subject_suffix == "UP":
                    msg = f"🟢 <b>DEVICE UP</b>\n{device.name} ({device.ip})\nResponse: {device.last_response_ms or 'N/A'}ms\nTime: {ts}"
                else:
                    msg = f"🟡 <b>SLOW RESPONSE</b>\n{device.name} ({device.ip})\n{device.last_response_ms:.0f}ms > {rule.threshold_ms}ms"
                await send_telegram_message(tg_ids, msg)

            logger.info(f"Alert fired: rule {rule.id} device {device.name} trigger {rule.trigger.value}")

    await session.commit()

from datetime import datetime
from html import escape
from telegram import Update
from telegram.ext import ContextTypes
from app.database import async_session_maker
from sqlalchemy import select
from app.models.alert_rule import AlertRule
from app.models.device import Device
from app.models.incident import Incident


async def handle_alerts(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with async_session_maker() as session:
        result = await session.execute(select(AlertRule).where(AlertRule.is_active == True).limit(10))
        rules = result.scalars().all()
    if not rules:
        await update.message.reply_text("No active alert rules.")
        return
    lines = ["⚠️ <b>Active Alert Rules</b>"]
    for r in rules:
        target = f"Device #{r.device_id}" if r.device_id else "All devices"
        lines.append(f"  #{r.id} {target} | {r.trigger.value} | {r.channel.value}")
    await update.message.reply_html("\n".join(lines))


async def handle_incidents(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with async_session_maker() as session:
        rows = (await session.execute(
            select(Incident, Device).join(Device, Incident.device_id == Device.id)
            .where(Incident.resolved_at.is_(None)).order_by(Incident.started_at).limit(30)
        )).all()
    if not rows:
        await update.message.reply_text("✅ Nothing is down.")
        return
    now = datetime.utcnow()
    lines = [f"🔴 <b>Down now: {len(rows)}</b>"]
    for incident, device in rows:
        minutes = int((now - incident.started_at).total_seconds() // 60)
        lines.append(f"  <b>{escape(device.name)}</b> ({device.ip}) for {minutes // 60}h {minutes % 60}m")
    await update.message.reply_html("\n".join(lines))


async def handle_mute(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args or []
    if len(args) < 2 or not args[-1].isdecimal() or not 1 <= int(args[-1]) <= 43200:
        await update.message.reply_text("Usage: /mute <ip_or_name|all> <minutes>")
        return
    minutes, query = int(args[-1]), " ".join(args[:-1])
    from app.routers.incidents import start_maintenance
    async with async_session_maker() as session:
        device = None
        if query.lower() != "all":
            device = (await session.execute(
                select(Device).where((Device.ip == query) | (Device.name == query))
            )).scalars().first()
            if not device:
                await update.message.reply_text(f"Device '{query}' not found.")
                return
        await start_maintenance(session, device.id if device else None, minutes, "Muted from Telegram",
                                f"telegram:{update.effective_user.id}")
    await update.message.reply_text(f"🔕 Alerts for {device.name if device else 'all devices'} muted for {minutes} min.")

from telegram import Update
from telegram.ext import ContextTypes
from app.database import async_session_maker
from sqlalchemy import select
from app.models.alert_rule import AlertRule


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


async def handle_mute(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("Mute functionality: use the web portal to set cooldown_minutes on an alert rule.")

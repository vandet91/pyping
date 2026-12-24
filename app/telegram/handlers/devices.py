from html import escape
from telegram import Update
from telegram.ext import ContextTypes
from app.database import async_session_maker
from sqlalchemy import select, func
from app.models.device import Device, DeviceStatus


async def handle_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with async_session_maker() as session:
        total_r = await session.execute(select(func.count(Device.id)))
        online_r = await session.execute(select(func.count(Device.id)).where(Device.status == DeviceStatus.online))
        offline_r = await session.execute(select(func.count(Device.id)).where(Device.status == DeviceStatus.offline))
        total = total_r.scalar_one()
        online = online_r.scalar_one()
        offline = offline_r.scalar_one()
    text = (
        f"📊 <b>Network Status</b>\n"
        f"Total: {total}\n"
        f"🟢 Online: {online}\n"
        f"🔴 Offline: {offline}\n"
        f"❓ Unknown: {total - online - offline}"
    )
    await update.message.reply_html(text)


async def handle_devices(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    filter_arg = (context.args[0] if context.args else "all").lower()
    async with async_session_maker() as session:
        q = select(Device).order_by(Device.no)
        if filter_arg == "online":
            q = q.where(Device.status == DeviceStatus.online)
        elif filter_arg == "offline":
            q = q.where(Device.status == DeviceStatus.offline)
        result = await session.execute(q.limit(20))
        devices = result.scalars().all()

    if not devices:
        await update.message.reply_text("No devices found.")
        return

    lines = []
    for d in devices:
        _s = d.status.value if hasattr(d.status, "value") else d.status
        icon = "🟢" if _s == "online" else ("🔴" if _s == "offline" else "❓")
        ms = f" {d.last_response_ms:.0f}ms" if d.last_response_ms else ""
        lines.append(f"{icon} <b>{escape(d.name)}</b> ({d.ip}){ms}")
    await update.message.reply_html("\n".join(lines))

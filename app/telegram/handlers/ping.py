from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from app.database import async_session_maker
from sqlalchemy import select
from app.models.device import Device


async def handle_ping(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args
    if not args:
        await update.message.reply_text("Usage: /ping <ip_or_name>")
        return
    query = args[0]
    async with async_session_maker() as session:
        result = await session.execute(
            select(Device).where((Device.ip == query) | (Device.name == query))
        )
        device = result.scalar_one_or_none()
        if not device:
            await update.message.reply_text(f"Device '{query}' not found.")
            return
        from app.services.ping_service import ping_one
        status, ms, error = await ping_one(device)
        icon = "🟢" if status.value == "online" else "🔴"
        text = f"{icon} <b>{device.name}</b> ({device.ip})\nStatus: {status.value}"
        if ms is not None:
            text += f"\nResponse: {ms:.1f}ms"
        if error:
            text += f"\nError: {error}"
        keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("Ping Again", callback_data=f"ping:{device.id}")]])
        await update.message.reply_html(text, reply_markup=keyboard)


async def handle_pingall(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Ping all active devices and report a summary."""
    await update.message.reply_text("⏳ Pinging all devices, please wait…")

    async with async_session_maker() as session:
        from app.services.ping_service import run_ping_cycle
        await run_ping_cycle(session, force=True)

        # Fetch fresh results
        result = await session.execute(select(Device).where(Device.is_active == True).order_by(Device.name))
        devices = result.scalars().all()

    if not devices:
        await update.message.reply_text("No active devices found.")
        return

    online, offline, lines = [], [], []
    for d in devices:
        s = d.status.value if hasattr(d.status, "value") else str(d.status)
        ms = f" {d.last_response_ms:.0f}ms" if d.last_response_ms else ""
        loc = f" [{d.location}]" if d.location else ""
        if s == "online":
            online.append(d)
            lines.append(f"🟢 <b>{d.name}</b> ({d.ip}){loc}{ms}")
        else:
            offline.append(d)
            lines.append(f"🔴 <b>{d.name}</b> ({d.ip}){loc}")

    summary = (
        f"📡 <b>Ping All — Done</b>\n"
        f"🟢 Online: {len(online)}  🔴 Offline: {len(offline)}  📊 Total: {len(devices)}\n"
        f"{'─' * 28}\n"
    )

    # Split into chunks of 30 devices so message doesn't exceed Telegram limit
    chunk_size = 30
    chunks = [lines[i:i+chunk_size] for i in range(0, len(lines), chunk_size)]
    await update.message.reply_html(summary + "\n".join(chunks[0]))
    for chunk in chunks[1:]:
        await update.message.reply_html("\n".join(chunk))

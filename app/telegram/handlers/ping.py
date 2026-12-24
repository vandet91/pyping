from html import escape
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from app.database import async_session_maker
from sqlalchemy import select, distinct
from app.models.device import Device


# ─── helpers ────────────────────────────────────────────────────────────────

async def _ping_devices(devices: list) -> tuple[list, list]:
    """Ping devices and store the results. Returns (online, offline)."""
    from app.services.ping_service import ping_and_record
    async with async_session_maker() as session:
        results = await ping_and_record(session, devices)
    online = [(r.device, r.response_ms) for r in results if r.status.value == "online"]
    offline = [(r.device, r.error) for r in results if r.status.value != "online"]
    return online, offline


async def ping_text(session, device: Device) -> str:
    """Ping one device, store the result and describe it."""
    from app.services.ping_service import ping_and_record
    results = await ping_and_record(session, [device])
    if not results:
        return "Device not found."
    r = results[0]
    icon = "🟢" if r.status.value == "online" else "🔴"
    text = f"{icon} <b>{escape(device.name)}</b> ({device.ip})\nStatus: {r.status.value}"
    if r.response_ms is not None:
        text += f"\nResponse: {r.response_ms:.1f}ms"
    if r.error:
        text += f"\nError: {escape(r.error)}"
    return text


def _offline_text(offline: list, title: str) -> str:
    if not offline:
        return f"✅ <b>{escape(title)}</b>\n\nAll devices are online!"
    lines = [f"⚠️ <b>{escape(title)}</b> — {len(offline)} failed\n"]
    for d, err in offline:
        loc = f" [{escape(d.location)}]" if d.location else ""
        lines.append(f"🔴 <b>{escape(d.name)}</b> ({d.ip}){loc}")
        if err:
            lines.append(f"   └ {escape(err)}")
    return "\n".join(lines)


def _chunked(text: str, size: int = 4000) -> list:
    lines = text.split("\n")
    chunks, buf, length = [], [], 0
    for line in lines:
        if length + len(line) + 1 > size:
            chunks.append("\n".join(buf))
            buf, length = [], 0
        buf.append(line)
        length += len(line) + 1
    if buf:
        chunks.append("\n".join(buf))
    return chunks


# ─── /ping <ip_or_name> ──────────────────────────────────────────────────────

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
        device = result.scalars().first()
        if not device:
            await update.message.reply_text(f"Device '{query}' not found.")
            return
        text = await ping_text(session, device)
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("🔄 Ping Again", callback_data=f"ping:{device.id}")
        ]])
        await update.message.reply_html(text, reply_markup=keyboard)


# ─── /pingall — ping all active non-exception devices, report failures only ──

async def handle_pingall(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("⏳ Pinging all devices…")
    async with async_session_maker() as session:
        result = await session.execute(
            select(Device)
            .where(Device.is_active == True, Device.is_exception == False)
            .order_by(Device.name)
        )
        devices = result.scalars().all()

    if not devices:
        await update.message.reply_text("No active devices found.")
        return

    online, offline = await _ping_devices(devices)
    summary = (
        f"📡 <b>Ping All — Done</b>\n"
        f"🟢 Online: {len(online)}  🔴 Failed: {len(offline)}  📊 Total: {len(devices)}"
    )
    await update.message.reply_html(summary)
    if offline:
        for chunk in _chunked(_offline_text(offline, "Failed Devices")):
            await update.message.reply_html(chunk)


# ─── /pingtype — show category list as inline buttons ────────────────────────

async def handle_pingtype(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with async_session_maker() as session:
        result = await session.execute(
            select(distinct(Device.device_type))
            .where(Device.is_active == True, Device.is_exception == False, Device.device_type != None)
            .order_by(Device.device_type)
        )
        types = [r[0] for r in result.fetchall() if r[0]]

    if not types:
        await update.message.reply_text("No device categories found.")
        return

    buttons = [
        InlineKeyboardButton(t.replace("_", " ").title(), callback_data=f"pingtype:{t}")
        for t in types
    ]
    rows = [buttons[i:i+2] for i in range(0, len(buttons), 2)]
    keyboard = InlineKeyboardMarkup(rows)
    await update.message.reply_text("📂 Select a device category to ping:", reply_markup=keyboard)


# ─── /pingloc — show location list as inline buttons ─────────────────────────

async def handle_pingloc(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with async_session_maker() as session:
        result = await session.execute(
            select(distinct(Device.location))
            .where(Device.is_active == True, Device.is_exception == False, Device.location != None)
            .order_by(Device.location)
        )
        locations = [r[0] for r in result.fetchall() if r[0]]

    if not locations:
        await update.message.reply_text("No locations found. Add locations to your devices first.")
        return

    buttons = [
        InlineKeyboardButton(loc, callback_data=f"pingloc:{loc}")
        for loc in locations
    ]
    rows = [buttons[i:i+2] for i in range(0, len(buttons), 2)]
    keyboard = InlineKeyboardMarkup(rows)
    await update.message.reply_text("📍 Select a location to ping:", reply_markup=keyboard)

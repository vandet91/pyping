import logging
from html import escape
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import TelegramError
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes
from app.config import settings

logger = logging.getLogger(__name__)

_app: Application | None = None


def _auth_guard(handler):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id if update.effective_user else None
        allowed = settings.allowed_telegram_ids
        if allowed and user_id not in allowed:
            if update.callback_query:
                await update.callback_query.answer("⛔ Unauthorized.", show_alert=True)
            elif update.effective_message:
                await update.effective_message.reply_text("⛔ Unauthorized.")
            return
        await handler(update, context)
    return wrapper


async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (
        "👋 <b>PyPing Bot</b>\n\n"
        "<b>Ping</b>\n"
        "/ping &lt;ip_or_name&gt; — Ping a single device\n"
        "/pingall — Ping all devices (failures only)\n"
        "/pingtype — Ping by category (shows list)\n"
        "/pingloc — Ping by location (shows list)\n\n"
        "<b>Monitor</b>\n"
        "/status — Network overview\n"
        "/devices [online|offline|all] — List devices\n"
        "/scan &lt;ip_or_name&gt; [ports] — Port scan\n"
        "/incidents — Devices that are down now\n"
        "/alerts — Active alert rules\n"
        "/mute &lt;device&gt; &lt;minutes&gt; — Mute alerts\n\n"
        "<b>Scheduler</b>\n"
        "/pause — Pause auto-ping\n"
        "/resume — Resume auto-ping\n\n"
        "/help — Show this message"
    )
    await update.message.reply_html(text)


async def handle_pause(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from app.scheduler.tasks import set_enabled
    await set_enabled(False)
    await update.message.reply_text("⏸ Scheduler paused.")


async def handle_resume(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from app.scheduler.tasks import set_enabled
    await set_enabled(True)
    await update.message.reply_text("▶️ Scheduler resumed.")


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from app.database import async_session_maker
    from app.models.device import Device
    from app.telegram.handlers.ping import _ping_devices, _offline_text, _chunked, ping_text
    from sqlalchemy import select

    query = update.callback_query
    await query.answer()
    data = query.data or ""

    # ── ping single device again ─────────────────────────────────────────────
    if data.startswith("ping:"):
        device_id = int(data.split(":")[1])
        async with async_session_maker() as session:
            device = await session.get(Device, device_id)
            if not device:
                await query.edit_message_text("Device not found.")
                return
            text = await ping_text(session, device)
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("🔄 Ping Again", callback_data=f"ping:{device_id}")
        ]])
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=keyboard)

    # ── ping by device type ──────────────────────────────────────────────────
    elif data.startswith("pingtype:"):
        device_type = data.split(":", 1)[1]
        title = device_type.replace("_", " ").title()
        await query.edit_message_text(f"⏳ Pinging <b>{title}</b> devices…", parse_mode="HTML")

        async with async_session_maker() as session:
            result = await session.execute(
                select(Device)
                .where(
                    Device.is_active == True,
                    Device.is_exception == False,
                    Device.device_type == device_type,
                )
                .order_by(Device.name)
            )
            devices = result.scalars().all()

        if not devices:
            await query.message.reply_text(f"No active devices of type '{device_type}'.")
            return

        online, offline = await _ping_devices(devices)
        summary = (
            f"📂 <b>{title}</b> — Done\n"
            f"🟢 Online: {len(online)}  🔴 Failed: {len(offline)}  📊 Total: {len(devices)}"
        )
        await query.message.reply_html(summary)
        if offline:
            for chunk in _chunked(_offline_text(offline, f"{title} — Failures")):
                await query.message.reply_html(chunk)

    # ── ping by location ─────────────────────────────────────────────────────
    elif data.startswith("pingloc:"):
        location = data.split(":", 1)[1]
        await query.edit_message_text(f"⏳ Pinging devices at <b>{escape(location)}</b>…", parse_mode="HTML")

        async with async_session_maker() as session:
            result = await session.execute(
                select(Device)
                .where(
                    Device.is_active == True,
                    Device.is_exception == False,
                    Device.location == location,
                )
                .order_by(Device.name)
            )
            devices = result.scalars().all()

        if not devices:
            await query.message.reply_text(f"No active devices at '{location}'.")
            return

        online, offline = await _ping_devices(devices)
        summary = (
            f"📍 <b>{escape(location)}</b> — Done\n"
            f"🟢 Online: {len(online)}  🔴 Failed: {len(offline)}  📊 Total: {len(devices)}"
        )
        await query.message.reply_html(summary)
        if offline:
            for chunk in _chunked(_offline_text(offline, f"{location} — Failures")):
                await query.message.reply_html(chunk)


def get_application() -> Application | None:
    return _app


async def start_bot() -> None:
    global _app
    if not settings.TELEGRAM_BOT_TOKEN:
        logger.info("No Telegram token configured, bot not started.")
        return

    from app.telegram.handlers.ping import handle_ping, handle_pingall, handle_pingtype, handle_pingloc
    from app.telegram.handlers.devices import handle_status, handle_devices
    from app.telegram.handlers.scan import handle_scan
    from app.telegram.handlers.alerts import handle_alerts, handle_incidents, handle_mute

    if not settings.allowed_telegram_ids:
        logger.warning("TELEGRAM_ALLOWED_USER_IDS is empty: anyone who finds the bot can use it.")

    _app = Application.builder().token(settings.TELEGRAM_BOT_TOKEN).build()

    commands = {
        "start":    handle_start,
        "help":     handle_start,
        "ping":     handle_ping,
        "pingall":  handle_pingall,
        "pingtype": handle_pingtype,
        "pingloc":  handle_pingloc,
        "status":   handle_status,
        "devices":  handle_devices,
        "scan":     handle_scan,
        "alerts":   handle_alerts,
        "incidents": handle_incidents,
        "mute":     handle_mute,
        "pause":    handle_pause,
        "resume":   handle_resume,
    }
    for cmd, handler in commands.items():
        _app.add_handler(CommandHandler(cmd, _auth_guard(handler)))
    _app.add_handler(CallbackQueryHandler(_auth_guard(handle_callback)))

    try:
        await _app.initialize()
        await _app.start()
        await _app.updater.start_polling(drop_pending_updates=True)
    except TelegramError as exc:
        # Monitoring must keep working without Telegram.
        logger.error("Telegram bot not started: %s Check TELEGRAM_BOT_TOKEN in .env, then restart PyPing.", exc)
        await _shut_down()
        return
    logger.info("Telegram bot started.")


async def stop_bot() -> None:
    if _app:
        await _shut_down()
        logger.info("Telegram bot stopped.")


async def _shut_down() -> None:
    global _app
    if _app.updater.running:
        await _app.updater.stop()
    if _app.running:
        await _app.stop()
    await _app.shutdown()
    _app = None

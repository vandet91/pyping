import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes
from app.config import settings

logger = logging.getLogger(__name__)

_app: Application | None = None


def _auth_guard(handler):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id if update.effective_user else None
        allowed = settings.allowed_telegram_ids
        if allowed and user_id not in allowed:
            await update.message.reply_text("Unauthorized.")
            return
        await handler(update, context)
    return wrapper


async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (
        "👋 <b>PyPing Bot</b>\n\n"
        "/ping &lt;ip_or_name&gt; — Ping a device\n"
        "/pingall — Ping ALL active devices\n"
        "/status — Network status overview\n"
        "/devices [online|offline|all] — List devices\n"
        "/scan &lt;ip_or_name&gt; [ports] — Port scan\n"
        "/alerts — Active alert rules\n"
        "/mute &lt;device&gt; &lt;minutes&gt; — Mute alerts\n"
        "/pause — Pause scheduler (admin)\n"
        "/resume — Resume scheduler (admin)\n"
        "/help — Show this message"
    )
    await update.message.reply_html(text)


async def handle_pause(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from app.scheduler.tasks import pause_scheduler
    pause_scheduler()
    await update.message.reply_text("Scheduler paused.")


async def handle_resume(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from app.scheduler.tasks import resume_scheduler
    resume_scheduler()
    await update.message.reply_text("Scheduler resumed.")


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    if data.startswith("ping:"):
        device_id = int(data.split(":")[1])
        from app.database import async_session_maker
        async with async_session_maker() as session:
            from app.models.device import Device
            device = await session.get(Device, device_id)
            if not device:
                await query.edit_message_text("Device not found.")
                return
            from app.services.ping_service import ping_one
            status, ms, error = await ping_one(device)
            icon = "🟢" if status.value == "online" else "🔴"
            text = f"{icon} <b>{device.name}</b> ({device.ip})\nStatus: {status.value}"
            if ms is not None:
                text += f"\nResponse: {ms:.1f}ms"
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
        keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("Ping Again", callback_data=f"ping:{device_id}")]])
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=keyboard)


def get_application() -> Application | None:
    return _app


async def start_bot() -> None:
    global _app
    if not settings.TELEGRAM_BOT_TOKEN:
        logger.info("No Telegram token configured, bot not started.")
        return

    from app.telegram.handlers.ping import handle_ping, handle_pingall
    from app.telegram.handlers.devices import handle_status, handle_devices
    from app.telegram.handlers.scan import handle_scan
    from app.telegram.handlers.alerts import handle_alerts, handle_mute

    _app = Application.builder().token(settings.TELEGRAM_BOT_TOKEN).build()

    guards = {
        "start": handle_start,
        "help": handle_start,
        "ping": handle_ping,
        "pingall": handle_pingall,
        "status": handle_status,
        "devices": handle_devices,
        "scan": handle_scan,
        "alerts": handle_alerts,
        "mute": handle_mute,
        "pause": handle_pause,
        "resume": handle_resume,
    }
    for cmd, handler in guards.items():
        _app.add_handler(CommandHandler(cmd, _auth_guard(handler)))
    _app.add_handler(CallbackQueryHandler(handle_callback))

    await _app.initialize()
    await _app.start()
    await _app.updater.start_polling(drop_pending_updates=True)
    logger.info("Telegram bot started.")


async def stop_bot() -> None:
    global _app
    if _app:
        await _app.updater.stop()
        await _app.stop()
        await _app.shutdown()
        _app = None
        logger.info("Telegram bot stopped.")

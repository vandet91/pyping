import logging
from typing import List
from app.config import settings

logger = logging.getLogger(__name__)


async def send_telegram_message(chat_ids: List[str], text: str) -> None:
    if not settings.TELEGRAM_BOT_TOKEN or not chat_ids:
        return
    try:
        from telegram import Bot
        bot = Bot(token=settings.TELEGRAM_BOT_TOKEN)
        for chat_id in chat_ids:
            cid = chat_id.strip()
            if not cid:
                continue
            try:
                await bot.send_message(chat_id=int(cid), text=text, parse_mode="HTML")
                logger.info(f"Telegram message sent to {cid}")
            except Exception as e:
                logger.error(f"Failed to send Telegram to {cid}: {e}")
    except Exception as e:
        logger.error(f"Telegram service error: {e}")


async def test_telegram(chat_id: str) -> bool:
    try:
        from telegram import Bot
        bot = Bot(token=settings.TELEGRAM_BOT_TOKEN)
        await bot.send_message(chat_id=int(chat_id), text="PyPing test message")
        return True
    except Exception as e:
        logger.error(f"Telegram test failed: {e}")
        return False

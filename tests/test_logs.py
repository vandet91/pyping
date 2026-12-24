import logging
import sys
from app.utils.logs import RedactingFormatter

TOKEN = "1234567890:" + "AAF_x-9" * 5


def test_bot_token_is_hidden_in_messages_and_tracebacks():
    try:
        raise RuntimeError(f"cannot reach https://api.telegram.org/bot{TOKEN}/getMe")
    except RuntimeError:
        record = logging.LogRecord("x", logging.ERROR, "", 1, "POST /bot%s/getUpdates at 12:30", (TOKEN,), sys.exc_info())
    text = RedactingFormatter("%(asctime)s %(message)s").format(record)
    assert TOKEN not in text and text.count("[bot token hidden]") == 2
    assert "getUpdates at 12:30" in text


def test_every_app_log_handler_hides_tokens():
    import app.main as main
    assert all(isinstance(h.formatter, RedactingFormatter) for h in (main._handler, main._console))


def test_uvicorn_style_handlers_are_wrapped():
    from app.utils.logs import redact_existing_handlers
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("UV %(message)s"))
    log = logging.getLogger("test-uvicorn")
    log.addHandler(handler)
    redact_existing_handlers("test-uvicorn")
    record = logging.LogRecord("x", logging.ERROR, "", 1, f"token `{TOKEN}` was rejected", (), None)
    assert handler.format(record) == "UV token `[bot token hidden]` was rejected"


async def test_app_keeps_running_when_telegram_rejects_the_token(monkeypatch, caplog):
    from telegram.error import InvalidToken
    from telegram.ext import Application
    from app.config import settings
    from app.telegram import bot

    async def rejected(self):
        raise InvalidToken("rejected by the server.")

    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setattr(Application, "initialize", rejected)
    await bot.start_bot()
    assert bot._app is None
    assert "Telegram bot not started" in caplog.text
    await bot.stop_bot()

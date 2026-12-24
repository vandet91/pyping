import logging
import re

# The Telegram API puts the bot token in every URL, so it turns up in request logs and tracebacks.
_BOT_TOKEN = re.compile(r"\d{6,}:[A-Za-z0-9_-]{30,}")


class RedactingFormatter(logging.Formatter):
    """Hides Telegram bot tokens anywhere in the finished log line, tracebacks included."""

    def format(self, record: logging.LogRecord) -> str:
        return _BOT_TOKEN.sub("[bot token hidden]", super().format(record))

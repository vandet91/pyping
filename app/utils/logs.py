import logging
import re

# The Telegram API puts the bot token in every URL, so it turns up in request logs and tracebacks.
_BOT_TOKEN = re.compile(r"\d{6,}:[A-Za-z0-9_-]{30,}")


def redact(text: str) -> str:
    return _BOT_TOKEN.sub("[bot token hidden]", text)


class RedactingFormatter(logging.Formatter):
    """Hides Telegram bot tokens anywhere in the finished log line, tracebacks included."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


class RedactingWrapper(logging.Formatter):
    """Adds the same protection to a formatter that someone else set up, such as uvicorn's."""

    def __init__(self, inner: logging.Formatter | None):
        super().__init__()
        self.inner = inner or logging.Formatter()

    def format(self, record: logging.LogRecord) -> str:
        return redact(self.inner.format(record))


def redact_existing_handlers(*logger_names: str) -> None:
    for name in logger_names:
        for handler in logging.getLogger(name).handlers:
            if not isinstance(handler.formatter, (RedactingFormatter, RedactingWrapper)):
                handler.setFormatter(RedactingWrapper(handler.formatter))

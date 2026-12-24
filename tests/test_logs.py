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

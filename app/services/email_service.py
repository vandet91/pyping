import logging
from typing import List
import aiosmtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from jinja2 import Environment, FileSystemLoader, select_autoescape
import os
from app.config import settings

logger = logging.getLogger(__name__)

_template_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "templates", "emails")
_jinja_env = Environment(loader=FileSystemLoader(_template_dir), autoescape=select_autoescape(["html"]))


async def send_email(recipients: List[str], subject: str, html_body: str) -> None:
    if not recipients:
        return
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.SMTP_FROM
    msg["To"] = ", ".join(recipients)
    msg.attach(MIMEText(html_body, "html"))
    try:
        await aiosmtplib.send(
            msg,
            hostname=settings.SMTP_HOST,
            port=settings.SMTP_PORT,
            username=settings.SMTP_USER or None,
            password=settings.SMTP_PASSWORD or None,
            use_tls=False,
            start_tls=settings.SMTP_TLS,
        )
        logger.info(f"Email sent to {recipients}: {subject}")
    except Exception as e:
        logger.error(f"Failed to send email: {e}")


async def send_alert_down(recipients: List[str], device_name: str, ip: str, location: str, timestamp: str) -> None:
    try:
        tmpl = _jinja_env.get_template("alert_down.html")
        html = tmpl.render(device_name=device_name, ip=ip, location=location, timestamp=timestamp)
    except Exception:
        html = f"<p>Device <b>{device_name}</b> ({ip}) is DOWN at {timestamp}.</p>"
    await send_email(recipients, f"[PyPing] Device DOWN: {device_name}", html)


async def send_alert_up(recipients: List[str], device_name: str, ip: str, location: str, timestamp: str, response_ms: float | None) -> None:
    try:
        tmpl = _jinja_env.get_template("alert_up.html")
        html = tmpl.render(device_name=device_name, ip=ip, location=location, timestamp=timestamp, response_ms=response_ms)
    except Exception:
        html = f"<p>Device <b>{device_name}</b> ({ip}) is UP at {timestamp}.</p>"
    await send_email(recipients, f"[PyPing] Device UP: {device_name}", html)


async def test_smtp() -> bool:
    try:
        async with aiosmtplib.SMTP(hostname=settings.SMTP_HOST, port=settings.SMTP_PORT) as smtp:
            if settings.SMTP_TLS:
                await smtp.starttls()
            if settings.SMTP_USER:
                await smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        return True
    except Exception as e:
        logger.error(f"SMTP test failed: {e}")
        return False

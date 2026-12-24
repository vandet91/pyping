from html import escape
from telegram import Update
from telegram.ext import ContextTypes
from app.database import async_session_maker
from sqlalchemy import select
from app.models.device import Device


async def handle_scan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args
    if not args:
        await update.message.reply_text("Usage: /scan <ip_or_name> [ports]\nPorts: 80,443 or 80-100 or web/db/remote/common")
        return
    query = args[0]
    ports_spec = args[1] if len(args) > 1 else "common"

    async with async_session_maker() as session:
        result = await session.execute(select(Device).where((Device.ip == query) | (Device.name == query)))
        device = result.scalars().first()

    ip = device.ip if device else query
    name = device.name if device else query

    await update.message.reply_text(f"Scanning {name} ({ip}) ports: {ports_spec}...")
    from app.services.port_scanner import scan_ports
    try:
        results = await scan_ports(ip, ports_spec)
    except ValueError as e:
        await update.message.reply_text(str(e))
        return
    open_ports = [r for r in results if r["state"] == "open"]
    if not open_ports:
        await update.message.reply_text(f"No open ports found on {name}.")
        return
    lines = [f"🔓 <b>Open ports on {escape(name)}</b>"]
    for r in open_ports[:20]:
        svc = f" ({r['service_name']})" if r["service_name"] else ""
        ms = f" {r['response_ms']:.0f}ms" if r["response_ms"] else ""
        lines.append(f"  Port {r['port']}{svc}{ms}")
    await update.message.reply_html("\n".join(lines))

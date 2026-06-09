from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")


DEFAULT_SETTINGS = [
    {"key": "ping_interval_seconds", "value": "60", "description": "How often to ping all devices (seconds)"},
    {"key": "ping_timeout_ms", "value": "1000", "description": "Ping timeout in milliseconds"},
    {"key": "ping_retries", "value": "3", "description": "Number of ping retries per device"},
    {"key": "scheduler_enabled", "value": "true", "description": "Enable/disable automatic ping scheduler"},
    {"key": "max_concurrent_pings", "value": "50", "description": "Maximum concurrent pings"},
    {"key": "max_scan_ports", "value": "1000", "description": "Maximum ports per scan"},
]

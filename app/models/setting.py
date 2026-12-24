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
    {"key": "log_retention_days", "value": "0", "description": "Delete ping logs older than this many days (0 = keep forever)"},
    {"key": "allow_registration", "value": "true", "description": "Let anyone create a viewer account from the login page"},
]

# Allowed range for each numeric setting; the rest are true/false.
INTEGER_SETTINGS = {
    "ping_interval_seconds": (10, 86400),
    "ping_timeout_ms": (100, 10000),
    "ping_retries": (1, 10),
    "max_concurrent_pings": (1, 200),
    "max_scan_ports": (1, 65535),
    "log_retention_days": (0, 3650),
}


def clean_setting(key: str, value: str) -> str:
    """The value to store. Raises ValueError when it isn't valid for this setting."""
    value = value.strip()
    if key in INTEGER_SETTINGS:
        low, high = INTEGER_SETTINGS[key]
        if not value.isdecimal() or not low <= int(value) <= high:
            raise ValueError(f"{key} must be a whole number from {low} to {high}")
        return str(int(value))
    if value.lower() not in ("true", "false"):
        raise ValueError(f"{key} must be true or false")
    return value.lower()

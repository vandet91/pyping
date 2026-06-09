import enum
from datetime import datetime
from sqlalchemy import Integer, String, Boolean, DateTime, Enum, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class AlertTrigger(str, enum.Enum):
    device_down = "device_down"
    device_up = "device_up"
    response_slow = "response_slow"


class AlertChannel(str, enum.Enum):
    email = "email"
    telegram = "telegram"
    both = "both"


class AlertRule(Base):
    __tablename__ = "alert_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=True)
    trigger: Mapped[AlertTrigger] = mapped_column(Enum(AlertTrigger), nullable=False)
    threshold_ms: Mapped[int | None] = mapped_column(Integer)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=1)
    channel: Mapped[AlertChannel] = mapped_column(Enum(AlertChannel), default=AlertChannel.email)
    email_recipients: Mapped[str] = mapped_column(String(1000), default="")
    telegram_chat_ids: Mapped[str] = mapped_column(String(500), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    cooldown_minutes: Mapped[int] = mapped_column(Integer, default=60)
    last_alerted_at: Mapped[datetime | None] = mapped_column(DateTime)

    device: Mapped["Device | None"] = relationship("Device", back_populates="alert_rules")

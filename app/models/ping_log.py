import enum
from datetime import datetime
from sqlalchemy import Integer, Float, String, DateTime, Enum, ForeignKey, Index, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class PingStatus(str, enum.Enum):
    online = "online"
    offline = "offline"
    timeout = "timeout"


class PingLog(Base):
    __tablename__ = "ping_logs"
    __table_args__ = (
        Index("ix_ping_logs_timestamp", "timestamp"),
        Index("ix_ping_logs_device_timestamp", "device_id", "timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[int] = mapped_column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    status: Mapped[PingStatus] = mapped_column(Enum(PingStatus), nullable=False)
    response_ms: Mapped[float | None] = mapped_column(Float)
    error_msg: Mapped[str | None] = mapped_column(Text)

    device: Mapped["Device"] = relationship("Device", back_populates="ping_logs")


class PortScanResult(Base):
    __tablename__ = "port_scan_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[int] = mapped_column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    service_name: Mapped[str | None] = mapped_column(String(100))
    response_ms: Mapped[float | None] = mapped_column(Float)

    device: Mapped["Device"] = relationship("Device", back_populates="port_scan_results")

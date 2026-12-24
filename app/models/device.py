import enum
from datetime import datetime
from sqlalchemy import String, Integer, Float, Boolean, DateTime, Enum, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class DeviceType(str, enum.Enum):
    # Network
    router = "router"
    switch = "switch"
    access_point = "access_point"
    firewall = "firewall"
    load_balancer = "load_balancer"
    modem = "modem"
    vpn_gateway = "vpn_gateway"
    wireless_controller = "wireless_controller"
    # Servers
    server = "server"
    web_server = "web_server"
    database_server = "database_server"
    mail_server = "mail_server"
    dns_server = "dns_server"
    file_server = "file_server"
    hypervisor = "hypervisor"
    # Storage
    nas = "nas"
    san = "san"
    # End devices
    workstation = "workstation"
    laptop = "laptop"
    tablet = "tablet"
    phone = "phone"
    voip_phone = "voip_phone"
    # Peripherals
    printer = "printer"
    scanner = "scanner"
    # Security & Surveillance
    camera = "camera"
    nvr = "nvr"
    dvr = "dvr"
    # Power
    ups = "ups"
    pdu = "pdu"
    # Smart / IoT
    iot = "iot"
    smart_tv = "smart_tv"
    raspberry_pi = "raspberry_pi"
    plc = "plc"
    # Other
    pos = "pos"
    other = "other"


class DeviceStatus(str, enum.Enum):
    online = "online"
    offline = "offline"
    unknown = "unknown"


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    no: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    ip: Mapped[str] = mapped_column(String(45), nullable=False)
    model: Mapped[str | None] = mapped_column(String(255))
    device_type: Mapped[DeviceType] = mapped_column(String(50), default=DeviceType.other)
    location: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[DeviceStatus] = mapped_column(Enum(DeviceStatus), default=DeviceStatus.unknown)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime)
    last_response_ms: Mapped[float | None] = mapped_column(Float)
    notes: Mapped[str | None] = mapped_column(Text)
    is_exception: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    ping_logs: Mapped[list["PingLog"]] = relationship("PingLog", back_populates="device", cascade="all, delete-orphan", passive_deletes=True)
    alert_rules: Mapped[list["AlertRule"]] = relationship("AlertRule", back_populates="device", cascade="all, delete-orphan", passive_deletes=True)
    port_scan_results: Mapped[list["PortScanResult"]] = relationship("PortScanResult", back_populates="device", cascade="all, delete-orphan", passive_deletes=True)

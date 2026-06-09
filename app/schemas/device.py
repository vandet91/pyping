from datetime import datetime
from pydantic import BaseModel, field_validator
import ipaddress
from app.models.device import DeviceType, DeviceStatus


class DeviceBase(BaseModel):
    name: str
    ip: str
    model: str | None = None
    device_type: DeviceType = DeviceType.other
    location: str | None = None
    notes: str | None = None
    is_exception: bool = False
    is_active: bool = True

    @field_validator("ip")
    @classmethod
    def validate_ip(cls, v: str) -> str:
        try:
            ipaddress.ip_address(v)
        except ValueError:
            raise ValueError(f"Invalid IP address: {v}")
        return v


class DeviceCreate(DeviceBase):
    pass


class DeviceUpdate(BaseModel):
    name: str | None = None
    ip: str | None = None
    model: str | None = None
    device_type: DeviceType | None = None
    location: str | None = None
    notes: str | None = None
    is_exception: bool | None = None
    is_active: bool | None = None

    @field_validator("ip")
    @classmethod
    def validate_ip(cls, v: str | None) -> str | None:
        if v is None:
            return v
        try:
            ipaddress.ip_address(v)
        except ValueError:
            raise ValueError(f"Invalid IP address: {v}")
        return v


class DeviceRead(DeviceBase):
    id: int
    no: int
    status: DeviceStatus
    last_seen: datetime | None
    last_response_ms: float | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PortScanResultRead(BaseModel):
    id: int
    device_id: int
    timestamp: datetime
    port: int
    state: str
    service_name: str | None
    response_ms: float | None

    model_config = {"from_attributes": True}

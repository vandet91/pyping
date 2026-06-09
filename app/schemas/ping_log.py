from datetime import datetime
from pydantic import BaseModel
from app.models.ping_log import PingStatus


class PingLogRead(BaseModel):
    id: int
    device_id: int
    timestamp: datetime
    status: PingStatus
    response_ms: float | None
    error_msg: str | None

    model_config = {"from_attributes": True}

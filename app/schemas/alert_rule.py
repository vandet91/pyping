from datetime import datetime
from pydantic import BaseModel
from app.models.alert_rule import AlertTrigger, AlertChannel


class AlertRuleBase(BaseModel):
    device_id: int | None = None
    trigger: AlertTrigger
    threshold_ms: int | None = None
    consecutive_failures: int = 1
    channel: AlertChannel = AlertChannel.email
    email_recipients: str = ""
    telegram_chat_ids: str = ""
    is_active: bool = True
    cooldown_minutes: int = 60


class AlertRuleCreate(AlertRuleBase):
    pass


class AlertRuleUpdate(BaseModel):
    device_id: int | None = None
    trigger: AlertTrigger | None = None
    threshold_ms: int | None = None
    consecutive_failures: int | None = None
    channel: AlertChannel | None = None
    email_recipients: str | None = None
    telegram_chat_ids: str | None = None
    is_active: bool | None = None
    cooldown_minutes: int | None = None


class AlertRuleRead(AlertRuleBase):
    id: int
    last_alerted_at: datetime | None

    model_config = {"from_attributes": True}

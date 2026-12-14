from datetime import datetime

from pydantic import BaseModel


class EventResponse(BaseModel):
    id: str
    type: str
    parking_id: str | None = None
    entity_id: str | None = None
    user_id: str | None = None
    payload: dict
    created_at: datetime

from datetime import datetime

from pydantic import BaseModel


class ExpiringReservationAlert(BaseModel):
    reservation_id: str
    parking_id: str
    space_id: str
    user_id: str
    starts_at: datetime
    confirm_deadline: datetime
    minutes_remaining: int


class LongSessionAlert(BaseModel):
    session_id: str
    parking_id: str
    space_id: str
    vehicle_id: str
    user_id: str
    entry_at: datetime
    duration_minutes: int

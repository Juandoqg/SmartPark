from datetime import timezone

from app.services.eventservice.event_errors import EventError
from app.services.eventservice.event_service import EventService


def _as_utc(value):
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class EventServiceImpl(EventService):
    def __init__(self, event_repository):
        self.event_repository = event_repository  # None under the PostgreSQL backend -> EventError 501

    async def list(self, parking_id=None, type=None, start=None, end=None, limit=100):
        if self.event_repository is None:
            raise EventError("Events are only available with the MongoDB backend", 501)
        if not 1 <= limit <= 500:
            raise EventError("limit must be between 1 and 500", 422)
        if start is not None:
            start = _as_utc(start)
        if end is not None:
            end = _as_utc(end)
        if start is not None and end is not None and start >= end:
            raise EventError("start must be before end", 422)
        return await self.event_repository.find(parking_id=parking_id, type=type, start=start, end=end, limit=limit)

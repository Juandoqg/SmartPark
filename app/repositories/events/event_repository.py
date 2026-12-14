from abc import ABC, abstractmethod


class EventRepository(ABC):
    @abstractmethod
    async def record(self, event: dict) -> None:
        """Append one event {type, parking_id, entity_id, user_id, payload, created_at}."""
    @abstractmethod
    async def find(self, parking_id, type, start, end, limit) -> list[dict]:
        """Events with start <= created_at < end, newest first; None filters are skipped."""

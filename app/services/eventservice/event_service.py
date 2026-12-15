from abc import ABC, abstractmethod


class EventService(ABC):
    @abstractmethod
    async def list(self, parking_id=None, type=None, start=None, end=None, limit=100) -> list[dict]:
        """Recorded business events, newest first, filtered by parking, type and time window."""

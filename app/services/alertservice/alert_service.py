from abc import ABC, abstractmethod


class AlertService(ABC):
    @abstractmethod
    async def reservations_expiring(self, within_minutes: int) -> list[dict]:
        """Pending reservations whose confirm deadline (starts_at + grace) falls within the next N minutes."""
    @abstractmethod
    async def long_sessions(self, over_minutes: int) -> list[dict]:
        """Active sessions older than N minutes."""

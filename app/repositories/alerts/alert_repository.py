from abc import ABC, abstractmethod


class AlertRepository(ABC):
    @abstractmethod
    async def find_pending_reservations_by_ids(self, ids: list[str]) -> list[dict]:
        """Pending reservations among the given ids (Redis path hydration)."""
    @abstractmethod
    async def find_pending_reservations_starting_between(self, starts_min, starts_max) -> list[dict]:
        """Pending reservations with starts_min <= starts_at <= starts_max (Mongo fallback)."""
    @abstractmethod
    async def find_active_sessions_by_ids(self, ids: list[str]) -> list[dict]:
        """Active sessions among the given ids (Redis path hydration)."""
    @abstractmethod
    async def find_active_sessions_entered_before(self, entry_before) -> list[dict]:
        """Active sessions with entry_at <= entry_before (Mongo fallback)."""

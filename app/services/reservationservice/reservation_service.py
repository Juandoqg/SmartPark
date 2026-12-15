from abc import ABC, abstractmethod


class ReservationService(ABC):
    @abstractmethod
    async def create(self, data, user): ...

    @abstractmethod
    async def list_mine(self, user): ...

    @abstractmethod
    async def cancel(self, reservation_id: str, user, reason: str):
        """Cancel a pending/confirmed reservation; the owner, a manager or an admin may cancel it."""

    @abstractmethod
    async def confirm(self, reservation_id: str, user): ...

    @abstractmethod
    async def resolve_no_shows(self) -> list[dict]:
        """Mark confirmed reservations past ends_at, and pending ones past the confirm grace, as no_show."""

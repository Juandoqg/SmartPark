from abc import ABC, abstractmethod


class ReservationService(ABC):
    @abstractmethod
    async def create(self, data, user): ...

    @abstractmethod
    async def list_mine(self, user): ...

    @abstractmethod
    async def cancel(self, reservation_id: str, user): ...

    @abstractmethod
    async def confirm(self, reservation_id: str, user): ...

    @abstractmethod
    async def expire_overdue(self) -> None:
        """Lazily expire pending reservations past start_at + RESERVATION_CONFIRM_GRACE_MINUTES."""

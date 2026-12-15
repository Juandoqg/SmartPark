from abc import ABC, abstractmethod


class ReservationRepository(ABC):
    @abstractmethod
    async def create(self, data: dict): ...

    @abstractmethod
    async def find_by_idempotency_key(self, user_id: str, key: str): ...

    @abstractmethod
    async def has_overlap(self, space_id: str, starts_at, ends_at): ...

    @abstractmethod
    async def find_by_user(self, user_id: str): ...

    @abstractmethod
    async def cancel(self, reservation_id: str, cancelled_by: str, reason: str, owner_id: str | None = None):
        """Set pending/confirmed -> cancelled with cancelled_by, cancelled_at and reason; owner_id limits it to the owner.
        Return the updated reservation or None."""

    @abstractmethod
    async def confirm(self, reservation_id: str, user_id: str):
        """Set pending -> confirmed for the owner; return the updated reservation or None."""

    @abstractmethod
    async def find_entry_reservation(self, space_id: str, user_id: str, now, hold_minutes: int, grace_minutes: int,
                                     reservation_id: str | None = None):
        """Pending/confirmed reservation of user_id for space_id whose hold window contains now (by id if given), or None."""

    @abstractmethod
    async def mark_completed(self, reservation_id: str, session_id: str):
        """Set pending/confirmed -> completed with session_id and resolved_at; return the updated reservation or None."""

    @abstractmethod
    async def resolve_no_shows(self, now, grace_minutes: int) -> list[dict]:
        """Set confirmed with ends_at <= now, and pending with starts_at < now - grace, to no_show with resolved_at.
        Return the id, parking_id and user_id of each resolved reservation. A second run resolves nothing."""

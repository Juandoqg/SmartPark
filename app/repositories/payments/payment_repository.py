from abc import ABC, abstractmethod


class PaymentRepository(ABC):
    @abstractmethod
    async def create(self, data: dict) -> dict:
        """Insert a payment; raise RepositoryConflictError on duplicate session_id or idempotency_key."""
    @abstractmethod
    async def find_by_idempotency_key(self, key: str) -> dict | None:
        """Return the payment registered with this idempotency key, if any."""
    @abstractmethod
    async def find_by_session(self, session_id: str) -> list[dict]:
        """Return all payments of a session."""

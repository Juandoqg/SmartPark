from abc import ABC, abstractmethod


class PaymentService(ABC):
    @abstractmethod
    async def register(self, session_id: str, data, user) -> dict:
        """Register the payment of a closed session; 404 unknown, 409 active/already paid."""
    @abstractmethod
    async def register_or_replay(self, session_id: str, data, user) -> tuple[dict, bool]:
        """Like register, plus True when the same idempotency key replayed the original payment (HTTP 200)."""
    @abstractmethod
    async def list_for_session(self, session_id: str, user) -> list[dict]:
        """List the payments of a session; 404 if the session does not exist."""

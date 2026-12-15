from datetime import datetime, timezone

from app.config.settings import settings
from app.repositories.ports import RepositoryConflictError
from app.services.eventservice.event_recorder import record_event
from app.services.paymentservice.payment_errors import PaymentError
from app.services.paymentservice.payment_service import PaymentService


class PaymentServiceImpl(PaymentService):
    def __init__(self, session_repository, payment_repository, cache=None, event_repository=None):
        self.session_repository = session_repository
        self.payment_repository = payment_repository  # None under the PostgreSQL backend -> PaymentError 501
        self.cache = cache
        self.event_repository = event_repository  # None -> no events recorded

    async def _find_visible_session(self, session_id, user):
        try:
            session = await self.session_repository.find_by_id(session_id)
        except (ValueError, TypeError):
            session = None
        if session is None:
            raise PaymentError("Sesión no encontrada", 404)
        if user.get("role") not in {"manager", "admin"} and session["user_id"] != user["id"]:
            raise PaymentError("No puedes consultar la sesión de otro usuario", 403)
        return session

    def _require_repository(self):
        if self.payment_repository is None:
            raise PaymentError("Los pagos solo están disponibles con MongoDB", 501)

    async def register(self, session_id, data, user):
        payment, _ = await self.register_or_replay(session_id, data, user)
        return payment

    async def register_or_replay(self, session_id, data, user):
        self._require_repository()
        session = await self._find_visible_session(session_id, user)
        stored = await self.payment_repository.find_by_idempotency_key(data.idempotency_key)
        if stored is not None:
            if stored["session_id"] != session["id"]:
                raise PaymentError("La clave de idempotencia ya fue utilizada para otra sesión", 409)
            return stored, True
        if session["status"] != "completed":
            raise PaymentError("La sesión sigue activa; debe cerrarse antes de pagar", 409)
        if session.get("payment_status") == "paid":
            raise PaymentError("La sesión ya fue pagada", 409)
        if self.cache and not await self.cache.acquire_idempotency_key(
            f"payment:{data.idempotency_key}", settings.REDIS_IDEMPOTENCY_TTL_SECONDS
        ):
            raise PaymentError("Ya existe un pago en curso con esta clave de idempotencia", 409)
        try:
            payment = await self.payment_repository.create({
                "session_id": session["id"], "parking_id": session["parking_id"], "user_id": session["user_id"],
                "amount": session["total_amount"], "method": data.method, "status": "paid",
                "idempotency_key": data.idempotency_key, "created_at": datetime.now(timezone.utc),
            })
        except RepositoryConflictError as exc:
            raise PaymentError(str(exc), 409) from exc
        await self.session_repository.mark_paid(session["id"])
        await record_event(self.event_repository, "payment.registered", session["parking_id"], payment["id"],
                           user["id"], {"session_id": session["id"], "amount": str(payment["amount"]),
                                        "method": data.method})
        return payment, False

    async def list_for_session(self, session_id, user):
        self._require_repository()
        session = await self._find_visible_session(session_id, user)
        return await self.payment_repository.find_by_session(session["id"])

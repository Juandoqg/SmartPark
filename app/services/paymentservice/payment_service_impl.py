from app.services.paymentservice.payment_service import PaymentService


class PaymentServiceImpl(PaymentService):
    def __init__(self, session_repository, payment_repository, cache=None):
        self.session_repository = session_repository
        self.payment_repository = payment_repository  # None under the PostgreSQL backend -> PaymentError 501
        self.cache = cache

    async def register(self, session_id, data, user):
        raise NotImplementedError("T2")

    async def list_for_session(self, session_id, user):
        raise NotImplementedError("T2")

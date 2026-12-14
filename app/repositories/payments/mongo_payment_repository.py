from app.repositories.payments.payment_repository import PaymentRepository


class MongoPaymentRepository(PaymentRepository):
    async def create(self, data):
        raise NotImplementedError("T2")

    async def find_by_idempotency_key(self, key):
        raise NotImplementedError("T2")

    async def find_by_session(self, session_id):
        raise NotImplementedError("T2")

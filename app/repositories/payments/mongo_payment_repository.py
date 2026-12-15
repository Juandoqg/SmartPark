from bson import ObjectId
from bson.decimal128 import Decimal128
from pymongo.errors import DuplicateKeyError

from app.database.mongodb import MongoDB
from app.repositories.payments.payment_repository import PaymentRepository
from app.repositories.ports import RepositoryConflictError


def _id(value):
    if not ObjectId.is_valid(value):
        raise ValueError("Identificador inválido")
    return ObjectId(value)


class MongoPaymentRepository(PaymentRepository):
    @staticmethod
    def collection():
        return MongoDB.get_database()["payments"]

    @staticmethod
    def _serialize(item):
        if item is None:
            return None
        item["id"] = str(item.pop("_id"))
        for key in ("session_id", "parking_id", "user_id"):
            if isinstance(item.get(key), ObjectId):
                item[key] = str(item[key])
        if isinstance(item.get("amount"), Decimal128):
            item["amount"] = item["amount"].to_decimal()
        return item

    async def create(self, data):
        values = dict(data)
        for key in ("session_id", "parking_id", "user_id"):
            values[key] = _id(values[key])
        values["amount"] = Decimal128(str(values["amount"]))
        try:
            result = await self.collection().insert_one(values)
        except DuplicateKeyError as exc:
            raise RepositoryConflictError("La sesión ya tiene un pago o la clave de idempotencia ya fue utilizada") from exc
        return self._serialize({"_id": result.inserted_id, **values})

    async def find_by_idempotency_key(self, key):
        return self._serialize(await self.collection().find_one({"idempotency_key": key}))

    async def find_by_session(self, session_id):
        return [self._serialize(item) async for item in
                self.collection().find({"session_id": _id(session_id)}).sort("created_at", 1)]

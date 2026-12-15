import asyncio
import random
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from bson import ObjectId
from bson.decimal128 import Decimal128
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from app.database.mongodb import MongoDB
from app.repositories.ports import RepositoryConflictError
from app.repositories.reservations.reservation_repository import ReservationRepository

# A crashed holder frees the space when its lock expires; a waiter gives up before that.
SPACE_LOCK_TTL_SECONDS = 15
SPACE_LOCK_WAIT_SECONDS = 5


def _id(value):
    if not ObjectId.is_valid(value):
        raise ValueError("Identificador inválido")
    return ObjectId(value)


class MongoReservationRepository(ReservationRepository):
    @staticmethod
    def collection():
        return MongoDB.get_database()["reservations"]

    @staticmethod
    def locks():
        return MongoDB.get_database()["space_locks"]

    @asynccontextmanager
    async def _space_lock(self, space_id):
        """Serialize reservations of one space (the MongoDB counterpart of Postgres' advisory lock).

        The lock document's `_id` is the space, so the unique `_id` index lets a single writer in,
        with or without Redis and across several backend instances.
        """
        token = ObjectId()
        deadline = time.monotonic() + SPACE_LOCK_WAIT_SECONDS
        while True:
            now = datetime.now(timezone.utc)
            try:
                # Matches only an expired lock; a live one makes the upsert collide on `_id`.
                await self.locks().update_one(
                    {"_id": space_id, "expires_at": {"$lte": now}},
                    {"$set": {"token": token, "expires_at": now + timedelta(seconds=SPACE_LOCK_TTL_SECONDS)}},
                    upsert=True)
                break
            except DuplicateKeyError as exc:
                if time.monotonic() >= deadline:
                    raise RepositoryConflictError(
                        "Hay otra operación reservando este espacio; intenta de nuevo") from exc
                await asyncio.sleep(random.uniform(0.01, 0.05))
        try:
            yield
        finally:
            await self.locks().delete_one({"_id": space_id, "token": token})

    @staticmethod
    def serialize(item):
        if item is None:
            return None
        item["id"] = str(item.pop("_id"))
        for key in ("parking_id", "space_id", "user_id", "vehicle_id", "tariff_id", "cancelled_by", "session_id"):
            if isinstance(item.get(key), ObjectId):
                item[key] = str(item[key])
        if isinstance(item.get("estimated_total"), Decimal128):
            item["estimated_total"] = item["estimated_total"].to_decimal()
        for key, value in item.get("tariff_snapshot", {}).items():
            if isinstance(value, Decimal128):
                item["tariff_snapshot"][key] = value.to_decimal()
        return item

    async def find_by_idempotency_key(self, user_id, key):
        return self.serialize(await self.collection().find_one({"user_id": _id(user_id), "idempotency_key": key}))

    async def has_overlap(self, space_id, starts_at, ends_at):
        return await self.collection().find_one({"space_id": _id(space_id), "status": {"$in": ["pending", "confirmed"]},
            "starts_at": {"$lt": ends_at}, "ends_at": {"$gt": starts_at}}, {"_id": 1}) is not None

    async def create(self, data):
        values = dict(data)
        for key in ("parking_id", "space_id", "user_id", "vehicle_id", "tariff_id"):
            values[key] = _id(values[key])
        values["estimated_total"] = Decimal128(str(values["estimated_total"]))
        values["tariff_snapshot"] = {key: Decimal128(str(value)) if key in {"hourly_rate", "reservation_rate"} else value
                                      for key, value in values["tariff_snapshot"].items()}
        # Checking and inserting under the lock keeps two overlapping requests from both passing the check.
        async with self._space_lock(values["space_id"]):
            if await self.has_overlap(data["space_id"], data["starts_at"], data["ends_at"]):
                raise RepositoryConflictError("El espacio ya está reservado en ese horario")
            try:
                result = await self.collection().insert_one(values)
            except DuplicateKeyError as exc:
                raise RepositoryConflictError("Ya existe una reserva con esta clave de idempotencia") from exc
        return self.serialize({"_id": result.inserted_id, **values})

    async def find_by_user(self, user_id):
        return [self.serialize(x) async for x in self.collection().find({"user_id": _id(user_id)}).sort("starts_at", -1)]

    async def cancel(self, reservation_id, cancelled_by, reason, owner_id=None):
        # Only a pending/confirmed reservation can be cancelled; a repeat cancel returns None (404), like Postgres.
        query = {"_id": _id(reservation_id), "status": {"$in": ["pending", "confirmed"]}}
        if owner_id is not None:
            query["user_id"] = _id(owner_id)
        now = datetime.now(timezone.utc)
        item = await self.collection().find_one_and_update(
            query,
            {"$set": {"status": "cancelled", "cancelled_by": _id(cancelled_by), "cancelled_at": now,
                      "cancellation_reason": reason, "updated_at": now}},
            return_document=ReturnDocument.AFTER)
        return self.serialize(item)

    async def confirm(self, reservation_id, user_id):
        item = await self.collection().find_one_and_update(
            {"_id": _id(reservation_id), "user_id": _id(user_id), "status": "pending"},
            {"$set": {"status": "confirmed", "updated_at": datetime.now(timezone.utc)}},
            return_document=ReturnDocument.AFTER)
        return self.serialize(item)

    async def find_entry_reservation(self, space_id, user_id, now, hold_minutes, grace_minutes, reservation_id=None):
        query = {
            "space_id": _id(space_id), "user_id": _id(user_id), "status": {"$in": ["pending", "confirmed"]},
            "starts_at": {"$lte": now + timedelta(minutes=hold_minutes)}, "ends_at": {"$gt": now},
            "$or": [{"status": "confirmed"}, {"status": "pending", "starts_at": {"$gte": now - timedelta(minutes=grace_minutes)}}],
        }
        if reservation_id:
            query["_id"] = _id(reservation_id)
        return self.serialize(await self.collection().find_one(query))

    async def mark_completed(self, reservation_id, session_id):
        now = datetime.now(timezone.utc)
        item = await self.collection().find_one_and_update(
            {"_id": _id(reservation_id), "status": {"$in": ["pending", "confirmed"]}},
            {"$set": {"status": "completed", "session_id": _id(session_id), "resolved_at": now, "updated_at": now}},
            return_document=ReturnDocument.AFTER)
        return self.serialize(item)

    async def resolve_no_shows(self, now, grace_minutes):
        unused = {"$or": [
            {"status": "confirmed", "ends_at": {"$lte": now}},
            {"status": "pending", "starts_at": {"$lt": now - timedelta(minutes=grace_minutes)}},
        ]}
        docs = [doc async for doc in self.collection().find(unused, {"_id": 1, "parking_id": 1, "user_id": 1})]
        if docs:
            # Re-checking the conditions keeps the update idempotent: a resolved reservation no longer matches.
            await self.collection().update_many(
                {"_id": {"$in": [doc["_id"] for doc in docs]}, **unused},
                {"$set": {"status": "no_show", "resolved_at": now, "updated_at": now}})
        return [{"id": str(doc["_id"]), "parking_id": str(doc["parking_id"]), "user_id": str(doc["user_id"])}
                for doc in docs]

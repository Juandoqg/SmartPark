from datetime import timedelta

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.database.mongodb import MongoDB
from app.repositories.parking_spaces.parking_space_repository import ParkingSpaceRepository
from app.repositories.ports import RepositoryConflictError


def _mongo_id(value: str):
    if not ObjectId.is_valid(value):
        raise ValueError("Identificador inválido")
    return ObjectId(value)


class MongoParkingSpaceRepository(ParkingSpaceRepository):
    @staticmethod
    def collection():
        return MongoDB.get_database()["parking_spaces"]

    @staticmethod
    def _serialize(space):
        if space is None:
            return None
        space["id"] = str(space.pop("_id"))
        space["parking_id"] = str(space["parking_id"])
        return space

    @classmethod
    async def create(cls, data: dict):
        data = {**data, "parking_id": _mongo_id(data["parking_id"])}
        try:
            result = await cls.collection().insert_one(data)
        except DuplicateKeyError as exc:
            raise RepositoryConflictError("Ya existe un espacio con ese código en la sede") from exc
        return {"id": str(result.inserted_id), **{**data, "parking_id": str(data["parking_id"])} }

    @classmethod
    async def find_by_id(cls, space_id: str):
        return cls._serialize(await cls.collection().find_one({"_id": _mongo_id(space_id)}))

    @classmethod
    async def find_by_parking(cls, parking_id: str, status: str | None = None, vehicle_type: str | None = None):
        query = {"parking_id": _mongo_id(parking_id)}
        if status:
            query["status"] = status
        if vehicle_type:
            query["allowed_vehicle_types"] = vehicle_type
        cursor = cls.collection().find(query).sort("space_code", 1)
        return [cls._serialize(space) async for space in cursor]

    @classmethod
    async def update(cls, space_id: str, data: dict):
        try:
            await cls.collection().update_one({"_id": _mongo_id(space_id)}, {"$set": data})
        except DuplicateKeyError as exc:
            raise RepositoryConflictError("Ya existe un espacio con ese código en la sede") from exc
        return await cls.find_by_id(space_id)

    @classmethod
    async def delete(cls, space_id: str):
        result = await cls.collection().delete_one({"_id": _mongo_id(space_id)})
        return result.deleted_count == 1

    @classmethod
    async def sync_reserved(cls, parking_id, now, hold_minutes, grace_minutes):
        db = MongoDB.get_database()
        scope = {"parking_id": _mongo_id(parking_id)} if parking_id else {}
        # Pending reservations past the confirm grace are expired by the reservation service, so they do not hold.
        holds = db["reservations"].find({
            **scope,
            "status": {"$in": ["pending", "confirmed"]},
            "starts_at": {"$lte": now + timedelta(minutes=hold_minutes)},
            "ends_at": {"$gt": now},
            "$or": [{"status": "confirmed"},
                    {"status": "pending", "starts_at": {"$gte": now - timedelta(minutes=grace_minutes)}}],
        }, {"space_id": 1})
        held_ids = list({doc["space_id"] async for doc in holds})
        spaces = cls.collection()
        affected = set()
        to_reserve = [doc async for doc in spaces.find(
            {**scope, "_id": {"$in": held_ids}, "status": "available"}, {"parking_id": 1})]
        if to_reserve:
            await spaces.update_many({"_id": {"$in": [doc["_id"] for doc in to_reserve]}, "status": "available"},
                                     {"$set": {"status": "reserved", "updated_at": now}})
            affected.update(str(doc["parking_id"]) for doc in to_reserve)
        to_release = [doc async for doc in spaces.find(
            {**scope, "status": "reserved", "_id": {"$nin": held_ids}}, {"parking_id": 1})]
        if to_release:
            await spaces.update_many({"_id": {"$in": [doc["_id"] for doc in to_release]}, "status": "reserved"},
                                     {"$set": {"status": "available", "updated_at": now}})
            affected.update(str(doc["parking_id"]) for doc in to_release)
        return sorted(affected)

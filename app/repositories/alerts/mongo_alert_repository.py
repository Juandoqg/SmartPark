from datetime import timezone

from bson import ObjectId

from app.database.mongodb import MongoDB
from app.repositories.alerts.alert_repository import AlertRepository


def _object_ids(ids):
    # Redis members come from our own writes; skip anything malformed instead of failing the alert.
    return [ObjectId(value) for value in ids if ObjectId.is_valid(value)]


def _serialize(item):
    item["id"] = str(item.pop("_id"))
    for key in ("parking_id", "space_id", "user_id", "vehicle_id"):
        if isinstance(item.get(key), ObjectId):
            item[key] = str(item[key])
    for key in ("starts_at", "entry_at"):
        value = item.get(key)
        if value is not None and value.tzinfo is None:
            item[key] = value.replace(tzinfo=timezone.utc)
    return item


class MongoAlertRepository(AlertRepository):
    @staticmethod
    def reservations():
        return MongoDB.get_database()["reservations"]

    @staticmethod
    def sessions():
        return MongoDB.get_database()["parking_sessions"]

    async def find_pending_reservations_by_ids(self, ids):
        object_ids = _object_ids(ids)
        if not object_ids:
            return []
        query = {"_id": {"$in": object_ids}, "status": "pending"}
        return [_serialize(item) async for item in self.reservations().find(query).sort("starts_at", 1)]

    async def find_pending_reservations_starting_between(self, starts_min, starts_max):
        query = {"status": "pending", "starts_at": {"$gte": starts_min, "$lte": starts_max}}
        return [_serialize(item) async for item in self.reservations().find(query).sort("starts_at", 1)]

    async def find_active_sessions_by_ids(self, ids):
        object_ids = _object_ids(ids)
        if not object_ids:
            return []
        query = {"_id": {"$in": object_ids}, "status": "active"}
        return [_serialize(item) async for item in self.sessions().find(query).sort("entry_at", 1)]

    async def find_active_sessions_entered_before(self, entry_before):
        query = {"status": "active", "entry_at": {"$lte": entry_before}}
        return [_serialize(item) async for item in self.sessions().find(query).sort("entry_at", 1)]

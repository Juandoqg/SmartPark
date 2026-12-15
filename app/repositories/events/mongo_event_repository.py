from app.database.mongodb import MongoDB
from app.repositories.events.event_repository import EventRepository


def _serialize(item):
    item["id"] = str(item.pop("_id"))
    return item


class MongoEventRepository(EventRepository):
    @staticmethod
    def collection():
        return MongoDB.get_database()["parking_events"]

    async def record(self, event):
        await self.collection().insert_one(dict(event))

    async def find(self, parking_id, type, start, end, limit):
        query = {}
        if parking_id is not None:
            query["parking_id"] = parking_id
        if type is not None:
            query["type"] = type
        bounds = {}
        if start is not None:
            bounds["$gte"] = start
        if end is not None:
            bounds["$lt"] = end
        if bounds:
            query["created_at"] = bounds
        cursor = self.collection().find(query).sort("created_at", -1).limit(limit)
        return [_serialize(item) async for item in cursor]

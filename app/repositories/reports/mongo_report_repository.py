from datetime import datetime, timezone

from bson import ObjectId
from bson.decimal128 import Decimal128

from app.database.mongodb import MongoDB
from app.repositories.reports.report_repository import ReportRepository

SPACE_STATUSES = ("available", "occupied", "reserved", "out_of_service")
BUCKET_MILLISECONDS = {"hour": 3_600_000, "day": 86_400_000}

# Joins each group with its parking document to expose the name and city.
PARKING_LOOKUP = [
    {"$lookup": {"from": "parkings", "localField": "parking_id", "foreignField": "_id", "as": "parking"}},
    {"$unwind": {"path": "$parking", "preserveNullAndEmptyArrays": True}},
]


def _id(value):
    if not ObjectId.is_valid(value):
        raise ValueError("Identificador inválido")
    return ObjectId(value)


def _count_when(status):
    return {"$sum": {"$cond": [{"$eq": ["$status", status]}, 1, 0]}}


class MongoReportRepository(ReportRepository):
    async def occupancy_by_parking(self, parking_id=None):
        """Current number of spaces per status for each parking."""
        pipeline = []
        if parking_id:
            pipeline.append({"$match": {"parking_id": _id(parking_id)}})
        pipeline += [
            {"$group": {
                "_id": "$parking_id",
                "total_spaces": {"$sum": 1},
                **{status: _count_when(status) for status in SPACE_STATUSES},
            }},
            {"$addFields": {"parking_id": "$_id"}},
            *PARKING_LOOKUP,
            {"$project": {
                "_id": 0,
                "parking_id": 1,
                "parking_name": "$parking.name",
                "city": "$parking.city",
                "total_spaces": 1,
                "by_status": {status: f"${status}" for status in SPACE_STATUSES},
                # Share of the spaces in service that are occupied right now.
                "occupancy_rate": {"$let": {
                    "vars": {"in_service": {"$subtract": ["$total_spaces", "$out_of_service"]}},
                    "in": {"$cond": [
                        {"$gt": ["$$in_service", 0]},
                        {"$round": [{"$multiply": [{"$divide": ["$occupied", "$$in_service"]}, 100]}, 2]},
                        0,
                    ]},
                }},
            }},
            {"$sort": {"parking_name": 1, "parking_id": 1}},
        ]
        cursor = await MongoDB.get_database()["parking_spaces"].aggregate(pipeline)
        return [self._serialize(item) async for item in cursor]

    async def revenue_by_parking(self, date_from, date_to, parking_id=None):
        """Revenue of the sessions completed in [date_from, date_to) per parking and currency."""
        match = {"status": "completed", "exit_at": {"$gte": date_from, "$lt": date_to}}
        if parking_id:
            match["parking_id"] = _id(parking_id)
        pipeline = [
            {"$match": match},
            {"$group": {
                "_id": {"parking_id": "$parking_id", "currency": "$tariff_snapshot.currency"},
                "revenue": {"$sum": "$total_amount"},
                "completed_sessions": {"$sum": 1},
                "average_duration_minutes": {"$avg": "$duration_minutes"},
            }},
            {"$addFields": {"parking_id": "$_id.parking_id"}},
            *PARKING_LOOKUP,
            {"$project": {
                "_id": 0,
                "parking_id": 1,
                "parking_name": "$parking.name",
                "city": "$parking.city",
                "currency": "$_id.currency",
                "revenue": 1,
                "completed_sessions": 1,
                "average_duration_minutes": {"$round": ["$average_duration_minutes", 2]},
            }},
            {"$sort": {"revenue": -1, "parking_id": 1}},
        ]
        cursor = await MongoDB.get_database()["parking_sessions"].aggregate(pipeline)
        return [self._serialize(item) async for item in cursor]

    async def users_behaviour(self, start=None, end=None, parking_id=None, limit=20):
        cursor = await MongoDB.get_database()["parking_sessions"].aggregate(
            users_behaviour_pipeline(start, end, parking_id=parking_id, limit=limit))
        return [self._serialize(item) async for item in cursor]

    @staticmethod
    def _serialize(item):
        # Peak-hours rows are grouped by time, not by parking, so they carry no parking_id.
        if "parking_id" in item:
            item["parking_id"] = str(item["parking_id"])
        if "user_id" in item:
            item["user_id"] = str(item["user_id"])
        if isinstance(item.get("revenue"), Decimal128):
            item["revenue"] = item["revenue"].to_decimal()
        if isinstance(item.get("total_spent"), Decimal128):
            item["total_spent"] = item["total_spent"].to_decimal()
        if isinstance(item.get("bucket_start"), datetime):
            item["bucket_start"] = item["bucket_start"].replace(tzinfo=timezone.utc)  # Mongo stores UTC, returns naive
        return item

    async def peak_hours(self, start=None, end=None, parking_id=None):
        cursor = await MongoDB.get_database()["parking_sessions"].aggregate(
            peak_hours_pipeline(start, end, parking_id=parking_id))
        return [self._serialize(item) async for item in cursor]

    async def sessions_summary(self, start=None, end=None, parking_id=None):
        cursor = await MongoDB.get_database()["parking_sessions"].aggregate(
            sessions_summary_pipeline(start, end, parking_id=parking_id))
        return [self._serialize(item) async for item in cursor]

    async def reservations_summary(self, start=None, end=None, parking_id=None):
        cursor = await MongoDB.get_database()["reservations"].aggregate(
            reservations_summary_pipeline(start, end, parking_id=parking_id))
        return [self._serialize(item) async for item in cursor]

    async def parkings_comparison(self, start=None, end=None):
        cursor = await MongoDB.get_database()["parkings"].aggregate(parkings_comparison_pipeline(start, end))
        return [self._serialize(item) async for item in cursor]

    async def occupancy_timeline(self, first_bucket_start, bucket_count, bucket, parking_id=None):
        cursor = await MongoDB.get_database()["parkings"].aggregate(
            occupancy_timeline_pipeline(first_bucket_start, bucket_count, bucket, parking_id=parking_id))
        return [self._serialize(item) async for item in cursor]


def _period(field, start, end):
    """Match on [start, end) for the given field; open bounds are skipped."""
    bounds = {}
    if start is not None:
        bounds["$gte"] = start
    if end is not None:
        bounds["$lt"] = end
    return {field: bounds} if bounds else {}


def _period_expr(field, start, end):
    """Same as _period but usable inside $expr (for $lookup sub-pipelines)."""
    conditions = []
    if start is not None:
        conditions.append({"$gte": [f"${field}", start]})
    if end is not None:
        conditions.append({"$lt": [f"${field}", end]})
    return conditions


def _filters(period, parking_id):
    match = dict(period)
    if parking_id:
        match["parking_id"] = _id(parking_id)
    return [{"$match": match}] if match else []


def peak_hours_pipeline(start=None, end=None, parking_id=None):
    """Session entries per ISO day of week (1=Mon..7=Sun) and UTC hour, most used first."""
    return [
        *_filters(_period("entry_at", start, end), parking_id),
        {"$group": {
            "_id": {"day_of_week": {"$isoDayOfWeek": "$entry_at"}, "hour": {"$hour": "$entry_at"}},
            "sessions_count": {"$sum": 1},
        }},
        {"$project": {
            "_id": 0,
            "day_of_week": "$_id.day_of_week",
            "hour": "$_id.hour",
            "sessions_count": 1,
        }},
        {"$sort": {"sessions_count": -1, "day_of_week": 1, "hour": 1}},
    ]


def sessions_summary_pipeline(start=None, end=None, parking_id=None):
    """Per parking: session totals and min/avg/max duration of the completed sessions."""
    completed_duration = {"$cond": [{"$eq": ["$status", "completed"]}, "$duration_minutes", None]}
    return [
        *_filters(_period("entry_at", start, end), parking_id),
        {"$group": {
            "_id": "$parking_id",
            "total_sessions": {"$sum": 1},
            "completed_sessions": _count_when("completed"),
            "avg_duration_minutes": {"$avg": completed_duration},
            "min_duration_minutes": {"$min": completed_duration},
            "max_duration_minutes": {"$max": completed_duration},
        }},
        {"$addFields": {"parking_id": "$_id"}},
        *PARKING_LOOKUP,
        {"$project": {
            "_id": 0,
            "parking_id": 1,
            "parking_name": "$parking.name",
            "city": "$parking.city",
            "total_sessions": 1,
            "completed_sessions": 1,
            "avg_duration_minutes": {"$round": ["$avg_duration_minutes", 2]},
            "min_duration_minutes": 1,
            "max_duration_minutes": 1,
        }},
        {"$sort": {"parking_name": 1, "parking_id": 1}},
    ]


def reservations_summary_pipeline(start=None, end=None, parking_id=None):
    """Per parking: reservation counts by status, filtered by reservation start."""
    statuses = ("pending", "confirmed", "cancelled", "expired", "completed")
    return [
        *_filters(_period("starts_at", start, end), parking_id),
        {"$group": {
            "_id": "$parking_id",
            **{status: _count_when(status) for status in statuses},
        }},
        {"$addFields": {"parking_id": "$_id"}},
        *PARKING_LOOKUP,
        {"$project": {
            "_id": 0,
            "parking_id": 1,
            "parking_name": "$parking.name",
            "city": "$parking.city",
            **{status: 1 for status in statuses},
        }},
        {"$sort": {"parking_name": 1, "parking_id": 1}},
    ]


def users_behaviour_pipeline(start=None, end=None, parking_id=None, limit=20):
    """Per user: sessions (by entry_at) and reservations (by starts_at) merged in one pass, top spenders first."""
    return [
        *_filters(_period("entry_at", start, end), parking_id),
        {"$project": {"_id": 0, "user_id": 1, "kind": {"$literal": "session"}, "status": 1,
                      "total_amount": 1, "duration_minutes": 1}},
        {"$unionWith": {"coll": "reservations", "pipeline": [
            *_filters(_period("starts_at", start, end), parking_id),
            {"$project": {"_id": 0, "user_id": 1, "kind": {"$literal": "reservation"}, "status": 1}},
        ]}},
        {"$group": {
            "_id": "$user_id",
            "sessions_count": {"$sum": {"$cond": [{"$eq": ["$kind", "session"]}, 1, 0]}},
            "total_spent": {"$sum": {"$cond": [{"$eq": ["$kind", "session"]}, "$total_amount", 0]}},
            "avg_duration_minutes": {"$avg": {"$cond": [
                {"$and": [{"$eq": ["$kind", "session"]}, {"$eq": ["$status", "completed"]}]},
                "$duration_minutes",
                None,
            ]}},
            "reservations_count": {"$sum": {"$cond": [{"$eq": ["$kind", "reservation"]}, 1, 0]}},
            "cancelled_reservations": {"$sum": {"$cond": [
                {"$and": [{"$eq": ["$kind", "reservation"]}, {"$eq": ["$status", "cancelled"]}]}, 1, 0]}},
        }},
        {"$addFields": {"user_id": "$_id"}},
        {"$lookup": {"from": "users", "localField": "_id", "foreignField": "_id", "as": "user"}},
        {"$unwind": {"path": "$user", "preserveNullAndEmptyArrays": True}},
        {"$project": {
            "_id": 0,
            "user_id": 1,
            "user_name": "$user.full_name",
            "sessions_count": 1,
            "total_spent": 1,
            "avg_duration_minutes": {"$round": ["$avg_duration_minutes", 2]},
            "reservations_count": 1,
            "cancelled_reservations": 1,
            "cancellation_rate": {"$cond": [
                {"$gt": ["$reservations_count", 0]},
                {"$round": [{"$multiply": [{"$divide": ["$cancelled_reservations", "$reservations_count"]}, 100]}, 2]},
                0,
            ]},
        }},
        {"$sort": {"total_spent": -1, "user_id": 1}},
        {"$limit": limit},
    ]


def parkings_comparison_pipeline(start=None, end=None):
    """Every parking: revenue and session count in [start, end) plus its current occupancy rate."""
    session_conditions = [{"$eq": ["$parking_id", "$$parking_id"]}, *_period_expr("entry_at", start, end)]
    return [
        {"$lookup": {
            "from": "parking_sessions",
            "let": {"parking_id": "$_id"},
            "pipeline": [
                {"$match": {"$expr": {"$and": session_conditions}}},
                {"$group": {
                    "_id": None,
                    "revenue": {"$sum": {"$cond": [{"$eq": ["$status", "completed"]}, "$total_amount", 0]}},
                    "sessions_count": {"$sum": 1},
                }},
            ],
            "as": "sessions",
        }},
        {"$lookup": {
            "from": "parking_spaces",
            "let": {"parking_id": "$_id"},
            "pipeline": [
                {"$match": {"$expr": {"$eq": ["$parking_id", "$$parking_id"]}}},
                {"$group": {
                    "_id": None,
                    "total_spaces": {"$sum": 1},
                    "occupied": _count_when("occupied"),
                    "out_of_service": _count_when("out_of_service"),
                }},
            ],
            "as": "spaces",
        }},
        {"$addFields": {"stats": {"$arrayElemAt": ["$spaces", 0]}, "totals": {"$arrayElemAt": ["$sessions", 0]}}},
        {"$project": {
            "_id": 0,
            "parking_id": "$_id",
            "parking_name": "$name",
            "city": 1,
            "revenue": {"$ifNull": ["$totals.revenue", 0]},
            "sessions_count": {"$ifNull": ["$totals.sessions_count", 0]},
            # Share of the spaces in service that are occupied right now.
            "occupancy_rate": {"$let": {
                "vars": {"in_service": {"$subtract": ["$stats.total_spaces", "$stats.out_of_service"]}},
                "in": {"$cond": [
                    {"$gt": ["$$in_service", 0]},
                    {"$round": [{"$multiply": [{"$divide": ["$stats.occupied", "$$in_service"]}, 100]}, 2]},
                    0,
                ]},
            }},
        }},
        {"$sort": {"revenue": -1, "parking_id": 1}},
    ]


def occupancy_timeline_pipeline(first_bucket_start, bucket_count, bucket, parking_id=None):
    """Per bucket: sessions overlapping it and occupancy over in-service spaces, summed across parkings."""
    size = BUCKET_MILLISECONDS[bucket]
    return [
        *([{"$match": {"_id": _id(parking_id)}}] if parking_id else []),
        {"$lookup": {"from": "parking_spaces", "let": {"parking_id": "$_id"}, "pipeline": [
            {"$match": {"$expr": {"$and": [{"$eq": ["$parking_id", "$$parking_id"]}, {"$ne": ["$status", "out_of_service"]}]}}},
            {"$count": "total"},
        ], "as": "spaces"}},
        {"$project": {
            "in_service": {"$ifNull": [{"$arrayElemAt": ["$spaces.total", 0]}, 0]},
            "bucket_index": {"$range": [0, bucket_count]},
        }},
        {"$unwind": "$bucket_index"},
        {"$project": {"in_service": 1, "bucket_start": {"$add": [first_bucket_start, {"$multiply": ["$bucket_index", size]}]}}},
        {"$addFields": {"bucket_end": {"$add": ["$bucket_start", size]}}},
        {"$lookup": {"from": "parking_sessions", "let": {"parking_id": "$_id", "bucket_start": "$bucket_start", "bucket_end": "$bucket_end"}, "pipeline": [
            {"$match": {"$expr": {"$and": [
                {"$eq": ["$parking_id", "$$parking_id"]},
                {"$lt": ["$entry_at", "$$bucket_end"]},
                {"$or": [{"$eq": [{"$ifNull": ["$exit_at", None]}, None]}, {"$gt": ["$exit_at", "$$bucket_start"]}]},
            ]}}},
            {"$count": "total"},
        ], "as": "sessions"}},
        {"$project": {"bucket_start": 1, "in_service": 1, "active_sessions": {"$ifNull": [{"$arrayElemAt": ["$sessions.total", 0]}, 0]}}},
        {"$group": {"_id": "$bucket_start", "active_sessions": {"$sum": "$active_sessions"}, "in_service": {"$sum": "$in_service"}}},
        {"$project": {"_id": 0, "bucket_start": "$_id", "active_sessions": 1, "occupancy_rate": {"$cond": [
            {"$gt": ["$in_service", 0]},
            {"$round": [{"$min": [100, {"$multiply": [{"$divide": ["$active_sessions", "$in_service"]}, 100]}]}, 2]},
            0,
        ]}}},
        {"$sort": {"bucket_start": 1}},
    ]

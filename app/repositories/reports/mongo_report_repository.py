from bson import ObjectId
from bson.decimal128 import Decimal128

from app.database.mongodb import MongoDB
from app.repositories.reports.report_repository import ReportRepository

SPACE_STATUSES = ("available", "occupied", "reserved", "out_of_service")
WEEKDAY_NAMES = {
    1: "Monday",
    2: "Tuesday",
    3: "Wednesday",
    4: "Thursday",
    5: "Friday",
    6: "Saturday",
    7: "Sunday",
}

# Confirmed reservations still open are "confirmed"; confirmed reservations whose
# ends_at already passed are "expired". $$NOW is resolved by MongoDB at query time.
RESERVATION_CLASSIFICATION = {
    "$switch": {
        "branches": [
            {"case": {"$eq": ["$status", "cancelled"]}, "then": "cancelled"},
            {
                "case": {"$and": [
                    {"$eq": ["$status", "confirmed"]},
                    {"$lt": ["$ends_at", "$$NOW"]},
                ]},
                "then": "expired",
            },
            {"case": {"$eq": ["$status", "confirmed"]}, "then": "confirmed"},
        ],
        "default": "other",
    },
}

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


def _date_filter(date_from, date_to):
    date_filter = {}
    if date_from is not None:
        date_filter["$gte"] = date_from
    if date_to is not None:
        date_filter["$lt"] = date_to
    return date_filter or None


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

    async def peak_hours(self, parking_id=None, date_from=None, date_to=None):
        """Sessions started per hour (UTC) and weekday, with their busiest buckets."""
        match = {}
        if parking_id:
            match["parking_id"] = _id(parking_id)
        date_filter = _date_filter(date_from, date_to)
        if date_filter:
            match["entry_at"] = date_filter

        def bucket(time_part):
            return [
                {"$group": {
                    "_id": {time_part: "$entry_at"},
                    "sessions": {"$sum": 1},
                    "completed_sessions": _count_when("completed"),
                    "average_duration_minutes": {"$avg": "$duration_minutes"},
                }},
                {"$sort": {"_id": 1}},
                {"$project": {
                    "_id": 0,
                    "hour" if time_part == "$hour" else "weekday": "$_id",
                    "sessions": 1,
                    "completed_sessions": 1,
                    "average_duration_minutes": {"$round": ["$average_duration_minutes", 2]},
                }},
            ]

        pipeline = [
            {"$match": match},
            {"$facet": {
                "by_hour": bucket("$hour"),
                "by_weekday": bucket("$dayOfWeek"),
                "total": [
                    {"$group": {
                        "_id": None,
                        "total_sessions": {"$sum": 1},
                        "average_duration_minutes": {"$avg": "$duration_minutes"},
                    }},
                    {"$project": {
                        "_id": 0,
                        "total_sessions": 1,
                        "average_duration_minutes": {"$round": ["$average_duration_minutes", 2]},
                    }},
                ],
            }},
        ]
        cursor = await MongoDB.get_database()["parking_sessions"].aggregate(pipeline)
        rows = [row async for row in cursor]
        facets = rows[0] if rows else {}
        by_hour = facets.get("by_hour", [])
        by_weekday = []
        for item in facets.get("by_weekday", []):
            # MongoDB numbers weekdays Sunday=1..Saturday=7; expose ISO Monday=1..Sunday=7.
            weekday = ((item["weekday"] + 5) % 7) + 1
            by_weekday.append({**item, "weekday": weekday, "weekday_name": WEEKDAY_NAMES[weekday]})
        by_weekday.sort(key=lambda item: item["weekday"])
        totals = facets.get("total") or []
        total = totals[0] if totals else {}
        return {
            "total_sessions": total.get("total_sessions", 0),
            "average_duration_minutes": total.get("average_duration_minutes"),
            "by_hour": by_hour,
            "by_weekday": by_weekday,
            "peak_hour": max(by_hour, key=lambda item: (item["sessions"], -item["hour"])) if by_hour else None,
            "peak_weekday": (
                max(by_weekday, key=lambda item: (item["sessions"], -item["weekday"])) if by_weekday else None
            ),
        }

    async def sessions(self, parking_id=None, status=None, date_from=None, date_to=None, limit=100):
        """Session history (newest first) plus duration and status totals."""
        match = {}
        if parking_id:
            match["parking_id"] = _id(parking_id)
        if status:
            match["status"] = status
        date_filter = _date_filter(date_from, date_to)
        if date_filter:
            match["entry_at"] = date_filter
        pipeline = [
            {"$match": match},
            {"$facet": {
                "summary": [
                    {"$group": {
                        "_id": None,
                        "total_sessions": {"$sum": 1},
                        "active_sessions": _count_when("active"),
                        "completed_sessions": _count_when("completed"),
                        "average_duration_minutes": {"$avg": "$duration_minutes"},
                    }},
                    {"$project": {
                        "_id": 0,
                        "total_sessions": 1,
                        "active_sessions": 1,
                        "completed_sessions": 1,
                        "average_duration_minutes": {"$round": ["$average_duration_minutes", 2]},
                    }},
                ],
                "sessions": [
                    {"$sort": {"entry_at": -1}},
                    {"$limit": limit},
                    *PARKING_LOOKUP,
                    {"$project": {
                        "_id": 0,
                        "session_id": "$_id",
                        "parking_id": 1,
                        "parking_name": "$parking.name",
                        "city": "$parking.city",
                        "space_id": 1,
                        "vehicle_id": 1,
                        "entry_at": 1,
                        "exit_at": 1,
                        "duration_minutes": 1,
                        "status": 1,
                        "total_amount": 1,
                    }},
                ],
            }},
        ]
        cursor = await MongoDB.get_database()["parking_sessions"].aggregate(pipeline)
        rows = [row async for row in cursor]
        facets = rows[0] if rows else {}
        summaries = facets.get("summary") or []
        summary = summaries[0] if summaries else {}
        return {
            "total_sessions": summary.get("total_sessions", 0),
            "active_sessions": summary.get("active_sessions", 0),
            "completed_sessions": summary.get("completed_sessions", 0),
            "average_duration_minutes": summary.get("average_duration_minutes"),
            "sessions": [self._serialize_session(item) for item in facets.get("sessions", [])],
        }

    async def reservations(self, parking_id=None, date_from=None, date_to=None):
        """Reservations classified as confirmed, cancelled or expired at query time."""
        match = {}
        if parking_id:
            match["parking_id"] = _id(parking_id)
        date_filter = _date_filter(date_from, date_to)
        if date_filter:
            match["starts_at"] = date_filter

        def counts(value):
            return {"$sum": {"$cond": [{"$eq": [value, "confirmed"]}, 1, 0]}}

        summary = [
            {"$group": {
                "_id": None,
                "total_reservations": {"$sum": 1},
                "confirmed": counts("$classification"),
                "cancelled": {"$sum": {"$cond": [{"$eq": ["$classification", "cancelled"]}, 1, 0]}},
                "expired": {"$sum": {"$cond": [{"$eq": ["$classification", "expired"]}, 1, 0]}},
                "other": {"$sum": {"$cond": [{"$eq": ["$classification", "other"]}, 1, 0]}},
            }},
            {"$project": {
                "_id": 0,
                "total_reservations": 1,
                "confirmed": 1,
                "cancelled": 1,
                "expired": 1,
                "other": 1,
            }},
        ]
        by_parking = [
            {"$group": {
                "_id": {"parking_id": "$parking_id", "classification": "$classification"},
                "count": {"$sum": 1},
            }},
            {"$group": {
                "_id": "$_id.parking_id",
                "total_reservations": {"$sum": "$count"},
                "confirmed": {"$sum": {"$cond": [{"$eq": ["$_id.classification", "confirmed"]}, "$count", 0]}},
                "cancelled": {"$sum": {"$cond": [{"$eq": ["$_id.classification", "cancelled"]}, "$count", 0]}},
                "expired": {"$sum": {"$cond": [{"$eq": ["$_id.classification", "expired"]}, "$count", 0]}},
                "other": {"$sum": {"$cond": [{"$eq": ["$_id.classification", "other"]}, "$count", 0]}},
            }},
            {"$addFields": {"parking_id": "$_id"}},
            *PARKING_LOOKUP,
            {"$project": {
                "_id": 0,
                "parking_id": 1,
                "parking_name": "$parking.name",
                "city": "$parking.city",
                "total_reservations": 1,
                "confirmed": 1,
                "cancelled": 1,
                "expired": 1,
                "other": 1,
            }},
            {"$sort": {"parking_name": 1, "parking_id": 1}},
        ]
        pipeline = [
            {"$match": match},
            {"$addFields": {"classification": RESERVATION_CLASSIFICATION}},
            {"$facet": {"summary": summary, "by_parking": by_parking}},
        ]
        cursor = await MongoDB.get_database()["reservations"].aggregate(pipeline)
        rows = [row async for row in cursor]
        facets = rows[0] if rows else {}
        summaries = facets.get("summary") or []
        summary_row = summaries[0] if summaries else {}
        parking_rows = facets.get("by_parking", [])
        for item in parking_rows:
            item["parking_id"] = str(item["parking_id"])
        return {
            "total_reservations": summary_row.get("total_reservations", 0),
            "confirmed": summary_row.get("confirmed", 0),
            "cancelled": summary_row.get("cancelled", 0),
            "expired": summary_row.get("expired", 0),
            "other": summary_row.get("other", 0),
            "by_parking": parking_rows,
        }

    async def comparison(self, date_from, date_to, parking_id=None):
        """Current occupancy and revenue in [date_from, date_to) side by side per parking."""
        occupancy = await self.occupancy_by_parking(parking_id)
        revenue = await self.revenue_by_parking(date_from, date_to, parking_id)
        rows = {}
        for item in occupancy:
            rows[item["parking_id"]] = {
                "parking_id": item["parking_id"],
                "parking_name": item.get("parking_name"),
                "city": item.get("city"),
                "total_spaces": item.get("total_spaces", 0),
                "by_status": dict(item.get("by_status") or {}),
                "occupancy_rate": item.get("occupancy_rate", 0),
                "completed_sessions": 0,
                "average_duration_minutes": None,
                "revenue_by_currency": {},
                "_duration_total": 0.0,
                "_duration_weight": 0,
            }
        for item in revenue:
            row = rows.get(item["parking_id"])
            if row is None:
                row = {
                    "parking_id": item["parking_id"],
                    "parking_name": item.get("parking_name"),
                    "city": item.get("city"),
                    "total_spaces": 0,
                    "by_status": {},
                    "occupancy_rate": 0,
                    "completed_sessions": 0,
                    "average_duration_minutes": None,
                    "revenue_by_currency": {},
                    "_duration_total": 0.0,
                    "_duration_weight": 0,
                }
                rows[item["parking_id"]] = row
            row["revenue_by_currency"][item.get("currency") or "unknown"] = item.get("revenue")
            sessions_count = item.get("completed_sessions") or 0
            row["completed_sessions"] += sessions_count
            average_duration = item.get("average_duration_minutes")
            if average_duration is not None and sessions_count:
                row["_duration_total"] += float(average_duration) * sessions_count
                row["_duration_weight"] += sessions_count
        result = []
        for row in rows.values():
            if row["_duration_weight"]:
                row["average_duration_minutes"] = round(row["_duration_total"] / row["_duration_weight"], 2)
            row.pop("_duration_total", None)
            row.pop("_duration_weight", None)
            result.append(row)
        result.sort(key=lambda item: (item.get("parking_name") or "", item["parking_id"]))
        return result

    @staticmethod
    def _serialize(item):
        item["parking_id"] = str(item["parking_id"])
        if isinstance(item.get("revenue"), Decimal128):
            item["revenue"] = item["revenue"].to_decimal()
        return item

    @staticmethod
    def _serialize_session(item):
        for key in ("session_id", "parking_id", "space_id", "vehicle_id"):
            if isinstance(item.get(key), ObjectId):
                item[key] = str(item[key])
        if isinstance(item.get("total_amount"), Decimal128):
            item["total_amount"] = item["total_amount"].to_decimal()
        return item

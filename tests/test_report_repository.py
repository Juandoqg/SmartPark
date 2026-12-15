from datetime import datetime, timezone
from decimal import Decimal

import pytest
from bson import ObjectId
from bson.decimal128 import Decimal128

from app.database.mongodb import MongoDB
from app.repositories.reports.mongo_report_repository import MongoReportRepository

PARKING_ID = "507f1f77bcf86cd799439011"


class FakeCursor:
    def __init__(self, items):
        self._items = items

    def __aiter__(self):
        async def generator():
            for item in self._items:
                yield item

        return generator()


class FakeCollection:
    def __init__(self, result):
        self.result = result
        self.pipelines = []

    async def aggregate(self, pipeline):
        self.pipelines.append(pipeline)
        items = self.result(pipeline) if callable(self.result) else self.result
        return FakeCursor(items)


class FakeDatabase:
    def __init__(self, collections):
        self.collections = collections

    def __getitem__(self, name):
        return self.collections[name]


def install_database(monkeypatch, **collections):
    monkeypatch.setattr(MongoDB, "database", FakeDatabase(collections))


@pytest.mark.asyncio
async def test_peak_hours_derives_peaks_and_uses_iso_weekdays(monkeypatch):
    sessions = FakeCollection([{
        "by_hour": [
            {"hour": 9, "sessions": 3, "completed_sessions": 2, "average_duration_minutes": 30.0},
            {"hour": 8, "sessions": 3, "completed_sessions": 1, "average_duration_minutes": 20.0},
        ],
        "by_weekday": [
            {"weekday": 1, "sessions": 4, "completed_sessions": 4, "average_duration_minutes": 30.0},
            {"weekday": 2, "sessions": 4, "completed_sessions": 3, "average_duration_minutes": 20.0},
        ],
        "total": [{"total_sessions": 8, "average_duration_minutes": 25.0}],
    }])
    install_database(monkeypatch, parking_sessions=sessions)

    result = await MongoReportRepository().peak_hours(parking_id=PARKING_ID)

    assert result["total_sessions"] == 8
    assert result["average_duration_minutes"] == 25.0
    assert result["peak_hour"]["hour"] == 8
    assert result["peak_weekday"]["weekday"] == 1
    assert [item["weekday"] for item in result["by_weekday"]] == [1, 7]
    assert [item["weekday_name"] for item in result["by_weekday"]] == ["Monday", "Sunday"]
    assert sessions.pipelines[0][0]["$match"]["parking_id"] == ObjectId(PARKING_ID)


@pytest.mark.asyncio
async def test_sessions_returns_summary_and_serializes_history(monkeypatch):
    session_id = ObjectId()
    parking_id = ObjectId()
    space_id = ObjectId()
    vehicle_id = ObjectId()
    entry_at = datetime(2026, 11, 10, 8, 0, tzinfo=timezone.utc)
    sessions = FakeCollection([{
        "summary": [{
            "total_sessions": 2,
            "active_sessions": 1,
            "completed_sessions": 1,
            "average_duration_minutes": 45.0,
        }],
        "sessions": [{
            "session_id": session_id,
            "parking_id": parking_id,
            "parking_name": "Sede Centro",
            "city": "Cali",
            "space_id": space_id,
            "vehicle_id": vehicle_id,
            "entry_at": entry_at,
            "exit_at": datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc),
            "duration_minutes": 60,
            "status": "completed",
            "total_amount": Decimal128("5000.00"),
        }],
    }])
    install_database(monkeypatch, parking_sessions=sessions)

    result = await MongoReportRepository().sessions(limit=5)

    assert result["total_sessions"] == 2
    assert result["active_sessions"] == 1
    assert result["completed_sessions"] == 1
    assert result["average_duration_minutes"] == 45.0
    item = result["sessions"][0]
    assert item["session_id"] == str(session_id)
    assert item["parking_id"] == str(parking_id)
    assert item["space_id"] == str(space_id)
    assert item["vehicle_id"] == str(vehicle_id)
    assert item["entry_at"] == entry_at
    assert item["total_amount"] == Decimal("5000.00")
    history = sessions.pipelines[0][1]["$facet"]["sessions"]
    assert history[0] == {"$sort": {"entry_at": -1}}
    assert history[1] == {"$limit": 5}


@pytest.mark.asyncio
async def test_reservations_classifies_with_now_and_serializes_parking_ids(monkeypatch):
    parking_id = ObjectId()
    reservations = FakeCollection([{
        "summary": [{
            "total_reservations": 4,
            "confirmed": 1,
            "cancelled": 1,
            "expired": 2,
            "other": 0,
        }],
        "by_parking": [{
            "parking_id": parking_id,
            "parking_name": "Sede Centro",
            "city": "Cali",
            "total_reservations": 4,
            "confirmed": 1,
            "cancelled": 1,
            "expired": 2,
            "other": 0,
        }],
    }])
    install_database(monkeypatch, reservations=reservations)

    result = await MongoReportRepository().reservations()

    assert result["total_reservations"] == 4
    assert result["confirmed"] == 1
    assert result["cancelled"] == 1
    assert result["expired"] == 2
    assert result["by_parking"][0]["parking_id"] == str(parking_id)
    pipeline = reservations.pipelines[0]
    switches = pipeline[1]["$addFields"]["classification"]["$switch"]["branches"]
    assert switches[0] == {
        "case": {"$eq": ["$status", "cancelled"]}, "then": "cancelled"
    }
    assert switches[1] == {
        "case": {"$and": [
            {"$eq": ["$status", "confirmed"]},
            {"$lt": ["$ends_at", "$$NOW"]},
        ]},
        "then": "expired",
    }
    assert switches[2] == {
        "case": {"$eq": ["$status", "confirmed"]}, "then": "confirmed"
    }


@pytest.mark.asyncio
async def test_comparison_merges_occupancy_and_revenue_per_parking(monkeypatch):
    spaces = FakeCollection([
        {
            "parking_id": "p1",
            "parking_name": "Sede Uno",
            "city": "Cali",
            "total_spaces": 10,
            "by_status": {
                "available": 5, "occupied": 4, "reserved": 1, "out_of_service": 0,
            },
            "occupancy_rate": 40.0,
        },
    ])
    sessions = FakeCollection([
        {
            "parking_id": "p1",
            "parking_name": "Sede Uno",
            "city": "Cali",
            "currency": "COP",
            "revenue": Decimal("30000.00"),
            "completed_sessions": 2,
            "average_duration_minutes": 30.0,
        },
        {
            "parking_id": "p2",
            "parking_name": "Sede Dos",
            "city": "Bogotá",
            "currency": "USD",
            "revenue": Decimal("10.00"),
            "completed_sessions": 1,
            "average_duration_minutes": 60.0,
        },
    ])
    install_database(monkeypatch, parking_spaces=spaces, parking_sessions=sessions)

    result = await MongoReportRepository().comparison(
        datetime(2026, 11, 1, tzinfo=timezone.utc),
        datetime(2026, 12, 1, tzinfo=timezone.utc),
    )

    rows = {row["parking_id"]: row for row in result}
    assert rows["p1"]["total_spaces"] == 10
    assert rows["p1"]["occupancy_rate"] == 40.0
    assert rows["p1"]["completed_sessions"] == 2
    assert rows["p1"]["average_duration_minutes"] == 30.0
    assert rows["p1"]["revenue_by_currency"] == {"COP": Decimal("30000.00")}
    assert rows["p2"]["total_spaces"] == 0
    assert rows["p2"]["occupancy_rate"] == 0
    assert rows["p2"]["completed_sessions"] == 1
    assert rows["p2"]["average_duration_minutes"] == 60.0
    assert rows["p2"]["revenue_by_currency"] == {"USD": Decimal("10.00")}

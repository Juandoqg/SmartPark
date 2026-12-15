from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from app.database.postgres import PostgresDB
from app.repositories.reports.postgres_report_repository import PostgresReportRepository
from app.repositories.reports.report_repository import ReportRepository

PARKING_ID = "11111111-1111-1111-1111-111111111111"


class FakeConnection:
    def __init__(self, fetch_rows=None, fetchrow_row=None):
        self.fetch_rows = fetch_rows or []
        self.fetchrow_row = fetchrow_row
        self.fetch_calls = []
        self.fetchrow_calls = []

    async def fetch(self, query, *args):
        self.fetch_calls.append((query, args))
        return self.fetch_rows

    async def fetchrow(self, query, *args):
        self.fetchrow_calls.append((query, args))
        return self.fetchrow_row


class Acquire:
    def __init__(self, connection):
        self.connection = connection

    async def __aenter__(self):
        return self.connection

    async def __aexit__(self, *args):
        return False


class FakePool:
    def __init__(self, connection):
        self.connection = connection

    def acquire(self):
        return Acquire(self.connection)


def install_pool(monkeypatch, connection):
    monkeypatch.setattr(PostgresDB, "pool", FakePool(connection))


def test_postgres_report_repository_implements_the_contract():
    repository = PostgresReportRepository()

    assert isinstance(repository, ReportRepository)


@pytest.mark.asyncio
async def test_peak_hours_builds_hour_and_weekday_buckets(monkeypatch):
    rows = [
        {
            "hour": 8, "weekday": None, "sessions": 3, "completed_sessions": 2,
            "average_duration_minutes": Decimal("75.00"),
        },
        {
            "hour": None, "weekday": 1, "sessions": 4, "completed_sessions": 3,
            "average_duration_minutes": Decimal("60.00"),
        },
        {
            "hour": None, "weekday": 7, "sessions": 4, "completed_sessions": 4,
            "average_duration_minutes": Decimal("50.00"),
        },
        {
            "hour": None, "weekday": None, "sessions": 6, "completed_sessions": 4,
            "average_duration_minutes": Decimal("60.00"),
        },
    ]
    connection = FakeConnection(fetch_rows=rows)
    install_pool(monkeypatch, connection)
    date_from = datetime(2026, 11, 1, tzinfo=timezone.utc)
    date_to = datetime(2026, 12, 1, tzinfo=timezone.utc)

    result = await PostgresReportRepository().peak_hours(
        parking_id=PARKING_ID, date_from=date_from, date_to=date_to
    )

    assert result["total_sessions"] == 6
    assert result["average_duration_minutes"] == 60.0
    assert result["by_hour"][0]["hour"] == 8
    assert result["by_hour"][0]["average_duration_minutes"] == 75.0
    assert [item["weekday"] for item in result["by_weekday"]] == [1, 7]
    assert [item["weekday_name"] for item in result["by_weekday"]] == ["Monday", "Sunday"]
    assert result["peak_hour"]["hour"] == 8
    assert result["peak_weekday"]["weekday"] == 1
    query, args = connection.fetch_calls[0]
    assert "GROUPING SETS ((hour), (weekday), ())" in query
    assert "AT TIME ZONE 'UTC'" in query
    assert args == (UUID(PARKING_ID), date_from, date_to)


@pytest.mark.asyncio
async def test_sessions_returns_summary_and_serialized_history(monkeypatch):
    session_id = UUID("22222222-2222-2222-2222-222222222222")
    parking_id = UUID(PARKING_ID)
    space_id = UUID("33333333-3333-3333-3333-333333333333")
    vehicle_id = UUID("44444444-4444-4444-4444-444444444444")
    entry_at = datetime(2026, 11, 10, 8, 0, tzinfo=timezone.utc)
    connection = FakeConnection(
        fetchrow_row={
            "total_sessions": 2,
            "active_sessions": 1,
            "completed_sessions": 1,
            "average_duration_minutes": Decimal("45.00"),
        },
        fetch_rows=[{
            "session_id": session_id,
            "parking_id": parking_id,
            "parking_name": "Sede Centro",
            "city": "Cali",
            "space_id": space_id,
            "vehicle_id": vehicle_id,
            "entry_at": entry_at,
            "exit_at": None,
            "duration_minutes": None,
            "status": "active",
            "total_amount": None,
        }],
    )
    install_pool(monkeypatch, connection)

    result = await PostgresReportRepository().sessions(status="active", limit=5)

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
    assert connection.fetchrow_calls[0][1] == ("active",)
    history_query, history_args = connection.fetch_calls[0]
    assert "LIMIT $2" in history_query
    assert history_args == ("active", 5)


@pytest.mark.asyncio
async def test_reservations_classifies_with_now_in_sql(monkeypatch):
    parking_id = UUID(PARKING_ID)
    connection = FakeConnection(fetch_rows=[
        {
            "parking_id": parking_id,
            "parking_name": "Sede Centro",
            "city": "Cali",
            "total_reservations": 3,
            "confirmed": 1,
            "cancelled": 1,
            "expired": 1,
            "other": 0,
        },
        {
            "parking_id": None,
            "parking_name": None,
            "city": None,
            "total_reservations": 3,
            "confirmed": 1,
            "cancelled": 1,
            "expired": 1,
            "other": 0,
        },
    ])
    install_pool(monkeypatch, connection)
    date_from = datetime(2026, 11, 1, tzinfo=timezone.utc)
    date_to = datetime(2026, 12, 1, tzinfo=timezone.utc)

    result = await PostgresReportRepository().reservations(date_from=date_from, date_to=date_to)

    assert result["total_reservations"] == 3
    assert result["confirmed"] == 1
    assert result["cancelled"] == 1
    assert result["expired"] == 1
    assert result["by_parking"][0]["parking_id"] == str(parking_id)
    query, args = connection.fetch_calls[0]
    assert "WHEN reservations.status = 'cancelled' THEN 'cancelled'" in query
    assert "reservations.ends_at < NOW()" in query
    assert "GROUPING SETS" in query
    assert args == (date_from, date_to)


@pytest.mark.asyncio
async def test_comparison_merges_occupancy_and_revenue(monkeypatch):
    repository = PostgresReportRepository()
    repository.occupancy_by_parking = AsyncMock(return_value=[{
        "parking_id": PARKING_ID,
        "parking_name": "Sede Uno",
        "city": "Cali",
        "total_spaces": 10,
        "by_status": {"available": 5, "occupied": 4, "reserved": 1, "out_of_service": 0},
        "occupancy_rate": 40.0,
    }])
    repository.revenue_by_parking = AsyncMock(return_value=[{
        "parking_id": PARKING_ID,
        "parking_name": "Sede Uno",
        "city": "Cali",
        "currency": "COP",
        "revenue": Decimal("30000.00"),
        "completed_sessions": 2,
        "average_duration_minutes": 30.0,
    }])
    date_from = datetime(2026, 11, 1, tzinfo=timezone.utc)
    date_to = datetime(2026, 12, 1, tzinfo=timezone.utc)

    result = await repository.comparison(date_from, date_to, parking_id=PARKING_ID)

    assert result[0]["total_spaces"] == 10
    assert result[0]["occupancy_rate"] == 40.0
    assert result[0]["completed_sessions"] == 2
    assert result[0]["average_duration_minutes"] == 30.0
    assert result[0]["revenue_by_currency"] == {"COP": Decimal("30000.00")}
    repository.occupancy_by_parking.assert_awaited_once_with(PARKING_ID)
    repository.revenue_by_parking.assert_awaited_once_with(date_from, date_to, PARKING_ID)

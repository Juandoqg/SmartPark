"""Report accuracy against hand-computed values (MongoDB aggregations; PostgreSQL answers 501)."""

from datetime import datetime, timedelta, timezone

import pytest

from tests.integration.support import (
    PREFIX, auth, create_parking, create_user, create_vehicle, enter, exit_session, ok, reserve, set_fields,
    utc_now,
)

pytestmark = pytest.mark.integration

UTC = timezone.utc


def _report(api, staff, path, **params):
    return api.get(f"{PREFIX}/reports/{path}", headers=auth(staff["admin"]), params=params)


def _stay(api, owner, parking, space_id, vehicle, *, age_minutes=None):
    session = ok(enter(api, owner["token"], parking, space_id, vehicle), 201).json()
    if age_minutes is not None:
        set_fields("mongodb", "parking_sessions", session["id"], entry_at=utc_now() - timedelta(minutes=age_minutes))
    return session


def test_postgres_serves_occupancy_and_revenue_and_501_for_mongo_only_reports(api, backend, staff):
    if backend == "mongodb":
        pytest.skip("covered by the MongoDB report tests below")
    parking = create_parking(api, staff, spaces=3)
    owner = create_user(api)
    first, second = (create_vehicle(api, owner) for _ in range(2))
    done = ok(enter(api, owner["token"], parking, parking.spaces[0], first), 201).json()
    ok(enter(api, owner["token"], parking, parking.spaces[1], second), 201)
    closed = ok(exit_session(api, owner["token"], done["id"])).json()

    occupancy = ok(_report(api, staff, "occupancy", parking_id=parking.id)).json()
    assert [(row["total_spaces"], row["by_status"]["occupied"], row["occupancy_rate"]) for row in occupancy] == [(3, 1, 33.33)]
    now = utc_now()
    params = {"date_from": (now - timedelta(days=1)).isoformat(), "date_to": (now + timedelta(minutes=1)).isoformat()}
    revenue = ok(_report(api, staff, "revenue", parking_id=parking.id, **params)).json()
    assert [(row["completed_sessions"], float(row["revenue"])) for row in revenue] == [(1, float(closed["total_amount"]))]

    assert _report(api, staff, "peak-hours").status_code == 501
    assert _report(api, staff, "sessions").status_code == 501
    assert _report(api, staff, "users").status_code == 501


def test_revenue_and_sessions_reports_match_hand_computed_values(api, backend, staff):
    if backend != "mongodb":
        pytest.skip("reports are MongoDB-only")
    parking = create_parking(api, staff, spaces=3, hourly="3500.00", increment=60)
    owner = create_user(api)
    vehicles = [create_vehicle(api, owner) for _ in range(3)]

    # 31 minutes -> 1 block -> 3500. 61 minutes -> 2 blocks -> 7000. One stay is still active.
    first = _stay(api, owner, parking, parking.spaces[0], vehicles[0], age_minutes=30)
    ok(exit_session(api, owner["token"], first["id"]))
    second = _stay(api, owner, parking, parking.spaces[1], vehicles[1], age_minutes=60)
    ok(exit_session(api, owner["token"], second["id"]))
    _stay(api, owner, parking, parking.spaces[2], vehicles[2])

    now = utc_now()
    revenue = ok(_report(api, staff, "revenue", date_from=(now - timedelta(hours=1)).isoformat(),
                         date_to=(now + timedelta(hours=1)).isoformat(), parking_id=parking.id)).json()
    assert len(revenue) == 1
    assert float(revenue[0]["revenue"]) == 10500.0
    assert revenue[0]["completed_sessions"] == 2
    assert revenue[0]["average_duration_minutes"] == 46.0  # (31 + 61) / 2

    sessions = ok(_report(api, staff, "sessions", parking_id=parking.id)).json()
    assert len(sessions) == 1
    assert sessions[0]["total_sessions"] == 3
    assert sessions[0]["completed_sessions"] == 2
    assert sessions[0]["avg_duration_minutes"] == 46.0
    assert sessions[0]["min_duration_minutes"] == 31
    assert sessions[0]["max_duration_minutes"] == 61


def test_peak_hours_count_entries_per_iso_weekday_and_utc_hour(api, backend, staff):
    if backend != "mongodb":
        pytest.skip("reports are MongoDB-only")
    parking = create_parking(api, staff, spaces=3)
    owner = create_user(api)
    vehicles = [create_vehicle(api, owner) for _ in range(3)]
    monday_14h = datetime(2025, 3, 3, 14, 20, tzinfo=UTC)
    monday_14h_later = datetime(2025, 3, 3, 14, 50, tzinfo=UTC)
    tuesday_8h = datetime(2025, 3, 4, 8, 5, tzinfo=UTC)
    for space, vehicle, entry_at in zip(parking.spaces, vehicles, (monday_14h, monday_14h_later, tuesday_8h)):
        session = ok(enter(api, owner["token"], parking, space, vehicle), 201).json()
        set_fields("mongodb", "parking_sessions", session["id"], entry_at=entry_at)

    peaks = ok(_report(api, staff, "peak-hours", parking_id=parking.id,
                       start="2025-03-01T00:00:00Z", end="2025-03-31T00:00:00Z")).json()

    assert peaks == [
        {"day_of_week": monday_14h.isoweekday(), "hour": 14, "sessions_count": 2},
        {"day_of_week": tuesday_8h.isoweekday(), "hour": 8, "sessions_count": 1},
    ]


def test_user_behaviour_report_is_sorted_by_spend_with_cancellation_rate(api, backend, staff):
    if backend != "mongodb":
        pytest.skip("reports are MongoDB-only")
    parking = create_parking(api, staff, spaces=4)
    heavy = create_user(api)
    light = create_user(api)
    heavy_vehicles = [create_vehicle(api, heavy), create_vehicle(api, heavy)]
    light_vehicle = create_vehicle(api, light)

    # Heavy user: two 1-minute stays (3500 each) and two reservations, one of them cancelled.
    for space, vehicle in zip(parking.spaces[:2], heavy_vehicles):
        session = _stay(api, heavy, parking, space, vehicle)
        ok(exit_session(api, heavy["token"], session["id"]))
    kept = ok(reserve(api, heavy["token"], parking, parking.spaces[2], heavy_vehicles[0]), 201).json()
    cancelled = ok(reserve(api, heavy["token"], parking, parking.spaces[3], heavy_vehicles[1]), 201).json()
    ok(api.post(f"{PREFIX}/reservations/{cancelled['id']}/cancel", headers=auth(heavy["token"]),
                json={"reason": "Cambio de planes"}))
    # Light user: one stay, no reservations.
    session = _stay(api, light, parking, parking.spaces[0], light_vehicle)
    ok(exit_session(api, light["token"], session["id"]))
    assert kept["status"] == "pending"

    users = ok(_report(api, staff, "users", parking_id=parking.id)).json()

    assert [item["user_id"] for item in users] == [heavy["id"], light["id"]]
    assert float(users[0]["total_spent"]) == 7000.0
    assert users[0]["sessions_count"] == 2
    assert users[0]["reservations_count"] == 2
    assert users[0]["cancelled_reservations"] == 1
    assert users[0]["cancellation_rate"] == 50.0
    assert float(users[1]["total_spent"]) == 3500.0
    assert users[1]["reservations_count"] == 0
    assert users[1]["cancellation_rate"] == 0


def test_money_reports_never_sum_different_currencies(api, backend, staff):
    if backend != "mongodb":
        pytest.skip("reports are MongoDB-only")
    parking = create_parking(api, staff, spaces=3)
    usd_tariff = ok(api.post(f"{PREFIX}/tariffs", headers=auth(staff["manager"]), json={
        "parking_id": parking.id, "name": "Carro hora USD", "vehicle_type": "carro",
        "currency": "USD", "hourly_rate": "10.00", "billing_increment_minutes": 60,
    }), 201).json()
    owner = create_user(api)
    cop_vehicle, usd_vehicle = create_vehicle(api, owner), create_vehicle(api, owner)

    # One 30-minute stay per currency: one billing block each -> 3500 COP and 10 USD.
    cop = _stay(api, owner, parking, parking.spaces[0], cop_vehicle, age_minutes=30)
    ok(exit_session(api, owner["token"], cop["id"]))
    usd = ok(enter(api, owner["token"], parking, parking.spaces[1], usd_vehicle,
                   tariff_id=usd_tariff["id"]), 201).json()
    set_fields("mongodb", "parking_sessions", usd["id"], entry_at=utc_now() - timedelta(minutes=30))
    ok(exit_session(api, owner["token"], usd["id"]))

    comparison = ok(_report(api, staff, "parkings-comparison")).json()
    rows = sorted((row for row in comparison if row["parking_id"] == parking.id), key=lambda row: row["currency"])
    assert [(row["currency"], float(row["revenue"]), row["sessions_count"]) for row in rows] == [
        ("COP", 3500.0, 1), ("USD", 10.0, 1)]
    assert all(row["occupancy_rate"] == rows[0]["occupancy_rate"] for row in rows)

    users = ok(_report(api, staff, "users", parking_id=parking.id)).json()
    spent = sorted((row for row in users if row["user_id"] == owner["id"]), key=lambda row: row["currency"])
    assert [(row["currency"], float(row["total_spent"])) for row in spent] == [("COP", 3500.0), ("USD", 10.0)]


def test_user_with_only_reservations_appears_with_null_currency_row(api, backend, staff):
    if backend != "mongodb":
        pytest.skip("reports are MongoDB-only")
    parking = create_parking(api, staff, spaces=2)
    owner = create_user(api)
    reserved = ok(reserve(api, owner["token"], parking, parking.spaces[0], create_vehicle(api, owner)), 201).json()
    assert reserved["status"] == "pending"

    users = ok(_report(api, staff, "users", parking_id=parking.id)).json()

    rows = [row for row in users if row["user_id"] == owner["id"]]
    assert len(rows) == 1
    assert rows[0]["currency"] is None
    assert float(rows[0]["total_spent"]) == 0
    assert rows[0]["sessions_count"] == 0
    assert rows[0]["avg_duration_minutes"] is None
    assert rows[0]["reservations_count"] == 1


def test_users_limit_counts_users_and_returns_every_currency_row(api, backend, staff):
    if backend != "mongodb":
        pytest.skip("reports are MongoDB-only")
    parking = create_parking(api, staff, spaces=3)
    usd_tariff = ok(api.post(f"{PREFIX}/tariffs", headers=auth(staff["manager"]), json={
        "parking_id": parking.id, "name": "Carro hora USD", "vehicle_type": "carro",
        "currency": "USD", "hourly_rate": "10.00", "billing_increment_minutes": 60,
    }), 201).json()
    owner = create_user(api)
    cop_vehicle, usd_vehicle = create_vehicle(api, owner), create_vehicle(api, owner)
    cop = _stay(api, owner, parking, parking.spaces[0], cop_vehicle, age_minutes=30)
    ok(exit_session(api, owner["token"], cop["id"]))
    usd = ok(enter(api, owner["token"], parking, parking.spaces[1], usd_vehicle,
                   tariff_id=usd_tariff["id"]), 201).json()
    set_fields("mongodb", "parking_sessions", usd["id"], entry_at=utc_now() - timedelta(minutes=30))
    ok(exit_session(api, owner["token"], usd["id"]))

    users = ok(_report(api, staff, "users", parking_id=parking.id, limit=1)).json()

    assert {row["user_id"] for row in users} == {owner["id"]}
    assert sorted(row["currency"] for row in users) == ["COP", "USD"]


def test_reservations_report_counts_no_show_and_legacy_expired_as_no_show(api, backend, staff):
    if backend != "mongodb":
        pytest.skip("reports are MongoDB-only")
    parking = create_parking(api, staff, spaces=3)
    owner = create_user(api)
    vehicles = [create_vehicle(api, owner) for _ in range(2)]
    missed = ok(reserve(api, owner["token"], parking, parking.spaces[0], vehicles[0]), 201).json()
    legacy = ok(reserve(api, owner["token"], parking, parking.spaces[1], vehicles[1]), 201).json()
    set_fields("mongodb", "reservations", missed["id"], status="no_show")
    set_fields("mongodb", "reservations", legacy["id"], status="expired")

    rows = ok(_report(api, staff, "reservations", parking_id=parking.id)).json()

    assert len(rows) == 1
    assert rows[0]["no_show"] == 2
    assert "expired" not in rows[0]


def test_occupancy_and_timeline_reports_count_overlapping_sessions(api, backend, staff):
    if backend != "mongodb":
        pytest.skip("reports are MongoDB-only")
    parking = create_parking(api, staff, spaces=3)
    owner = create_user(api)
    vehicles = [create_vehicle(api, owner) for _ in range(2)]

    occupancy = ok(_report(api, staff, "occupancy", parking_id=parking.id)).json()
    assert occupancy[0]["total_spaces"] == 3
    assert occupancy[0]["occupancy_rate"] == 0

    # Two stays on 2025-03-03: 10:10-11:20 and 10:50-12:00 (UTC).
    stays = [
        (vehicles[0], parking.spaces[0], datetime(2025, 3, 3, 10, 10, tzinfo=UTC), datetime(2025, 3, 3, 11, 20, tzinfo=UTC)),
        (vehicles[1], parking.spaces[1], datetime(2025, 3, 3, 10, 50, tzinfo=UTC), datetime(2025, 3, 3, 12, 0, tzinfo=UTC)),
    ]
    for vehicle, space, entry_at, exit_at in stays:
        session = _stay(api, owner, parking, space, vehicle)
        ok(exit_session(api, owner["token"], session["id"]))
        set_fields("mongodb", "parking_sessions", session["id"], entry_at=entry_at, exit_at=exit_at)

    timeline = ok(_report(api, staff, "occupancy-timeline", parking_id=parking.id, bucket="hour",
                          start="2025-03-03T10:00:00Z", end="2025-03-03T13:00:00Z")).json()

    buckets = [(datetime.fromisoformat(item["bucket_start"]).astimezone(UTC).hour, item["active_sessions"])
               for item in timeline]
    assert buckets == [(10, 2), (11, 2), (12, 0)]

    too_many = _report(api, staff, "occupancy-timeline", parking_id=parking.id, bucket="hour",
                       start="2025-01-01T00:00:00Z", end="2025-03-01T00:00:00Z")
    assert too_many.status_code == 422  # more than 744 hourly buckets

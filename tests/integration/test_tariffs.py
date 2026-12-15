"""Tariff routes and the session exit total (billing increment rounding)."""

from datetime import timedelta
from decimal import Decimal

import pytest

from tests.integration.support import (
    PREFIX, auth, create_parking, create_user, create_vehicle, enter, exit_session, ok, set_fields, utc_now,
)

pytestmark = pytest.mark.integration


def test_tariff_routes_create_list_and_check_parking_id(api, backend, staff):
    parking = create_parking(api, staff, spaces=0)
    other = create_parking(api, staff, spaces=0)
    manager = auth(staff["manager"])

    by_body = ok(api.post(f"{PREFIX}/tariffs", headers=manager, json={
        "parking_id": parking.id, "name": "Moto hora", "vehicle_type": "moto",
        "hourly_rate": "1500.00", "reservation_rate": "500.00",
    }), 201).json()
    nested = ok(api.post(f"{PREFIX}/parkings/{parking.id}/tariffs", headers=manager, json={
        "name": "Moto noche", "vehicle_type": "moto", "hourly_rate": "900.00",
    }), 201).json()
    assert nested["parking_id"] == parking.id

    # A body parking_id that differs from the path is a validation error.
    mismatch = api.post(f"{PREFIX}/parkings/{parking.id}/tariffs", headers=manager, json={
        "parking_id": other.id, "name": "Moto", "vehicle_type": "moto", "hourly_rate": "900.00",
    })
    assert mismatch.status_code == 422

    listed = ok(api.get(f"{PREFIX}/tariffs", headers=auth(staff["admin"]),
                        params={"parking_id": parking.id, "vehicle_type": "moto"})).json()
    assert {tariff["id"] for tariff in listed} == {by_body["id"], nested["id"]}


@pytest.mark.parametrize(("increment", "expected"), [
    (60, "7000.00"),  # 91 min -> 2 blocks of 60 -> 2 x 3500
    (30, "7000.00"),  # 91 min -> 4 blocks of 30 -> 2 h x 3500
    (15, "6125.00"),  # 91 min -> 7 blocks of 15 -> 105 min x 3500 / 60
])
def test_exit_total_bills_whole_increments(api, backend, staff, increment, expected):
    parking = create_parking(api, staff, spaces=1, hourly="3500.00", increment=increment)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    session = ok(enter(api, owner["token"], parking, parking.spaces[0], vehicle), 201).json()
    # Age the entry by 90 minutes so the exit bills a known duration (the exit itself adds seconds).
    set_fields(backend, "parking_sessions", session["id"], entry_at=utc_now() - timedelta(minutes=90))

    closed = ok(exit_session(api, owner["token"], session["id"])).json()

    assert closed["status"] == "completed"
    assert closed["duration_minutes"] == 91
    assert Decimal(str(closed["total_amount"])) == Decimal(expected)

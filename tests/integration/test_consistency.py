"""Data consistency when operations fail: rejected writes leave no partial rows."""

from datetime import timedelta

import pytest

from tests.integration.support import (
    PREFIX, auth, available_count, count_rows, create_parking, create_user, create_vehicle, enter, idem_key, ok,
    reserve, space_status, utc_now,
)

pytestmark = pytest.mark.integration


def test_rejected_entries_write_nothing(api, backend, staff):
    parking = create_parking(api, staff, spaces=2)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    ok(enter(api, owner["token"], parking, parking.spaces[0], vehicle), 201)

    # The same vehicle already has an active session.
    assert enter(api, owner["token"], parking, parking.spaces[1], vehicle).status_code == 409
    # A motorcycle is not allowed in a car-only space: rejected before any write.
    moto = create_vehicle(api, owner, vehicle_type="moto")
    assert enter(api, owner["token"], parking, parking.spaces[1], moto).status_code == 409

    assert count_rows(backend, "parking_sessions", parking_id=parking.id) == 1
    assert space_status(api, staff, parking.spaces[1]) == "available"
    assert available_count(api, staff, parking) == 1


def test_repeated_entry_with_the_same_key_returns_the_original_session(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    key = idem_key()

    first = ok(enter(api, owner["token"], parking, parking.spaces[0], vehicle, idempotency_key=key), 201).json()
    again = ok(enter(api, owner["token"], parking, parking.spaces[0], vehicle, idempotency_key=key), 201).json()

    assert again["id"] == first["id"]
    assert count_rows(backend, "parking_sessions", parking_id=parking.id) == 1


def test_conflicting_reservation_writes_nothing(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    first_owner = create_user(api)
    second_owner = create_user(api)
    start = utc_now() + timedelta(hours=3)
    ok(reserve(api, first_owner["token"], parking, parking.spaces[0], create_vehicle(api, first_owner),
               start=start, hours=2), 201)

    overlapping = reserve(api, second_owner["token"], parking, parking.spaces[0],
                          create_vehicle(api, second_owner), start=start + timedelta(minutes=30), hours=2)

    assert overlapping.status_code == 409
    assert count_rows(backend, "reservations", space_id=parking.spaces[0]) == 1
    assert ok(api.get(f"{PREFIX}/reservations", headers=auth(second_owner["token"]))).json() == []

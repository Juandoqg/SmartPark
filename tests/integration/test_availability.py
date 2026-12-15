"""Availability updates: entries, exits, reserved spaces (S17) and entry with a reservation (S18)."""

from datetime import timedelta

import pytest

from tests.integration.support import (
    PREFIX, auth, available_count, create_parking, create_user, create_vehicle, enter, exit_session, ok,
    reserve, space_status, utc_now,
)

pytestmark = pytest.mark.integration


def test_availability_follows_entries_and_exits(api, backend, staff):
    parking = create_parking(api, staff, spaces=3)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    assert available_count(api, staff, parking) == 3

    session = ok(enter(api, owner["token"], parking, parking.spaces[0], vehicle), 201).json()
    assert available_count(api, staff, parking) == 2
    assert space_status(api, staff, parking.spaces[0]) == "occupied"

    ok(exit_session(api, owner["token"], session["id"]))
    assert available_count(api, staff, parking) == 3


def test_space_is_held_during_the_reservation_window_and_released_on_cancel(api, backend, staff):
    parking = create_parking(api, staff, spaces=2)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    # Starts in 2 minutes, so the 15-minute hold window already contains now (S17).
    created = ok(reserve(api, owner["token"], parking, parking.spaces[0], vehicle,
                         start=utc_now() + timedelta(minutes=2), hours=1), 201).json()

    assert space_status(api, staff, parking.spaces[0]) == "reserved"
    assert available_count(api, staff, parking) == 1

    ok(api.post(f"{PREFIX}/reservations/{created['id']}/cancel", headers=auth(owner["token"]),
                json={"reason": "Cambio de planes"}))
    assert space_status(api, staff, parking.spaces[0]) == "available"
    assert available_count(api, staff, parking) == 2


def test_only_the_reservation_owner_can_enter_a_held_space(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    owner = create_user(api)
    other = create_user(api)
    owner_vehicle = create_vehicle(api, owner)
    other_vehicle = create_vehicle(api, other)
    reservation = ok(reserve(api, owner["token"], parking, parking.spaces[0], owner_vehicle,
                             start=utc_now() + timedelta(minutes=2), hours=1), 201).json()

    intruder = enter(api, other["token"], parking, parking.spaces[0], other_vehicle)
    assert intruder.status_code == 409

    entry = enter(api, owner["token"], parking, parking.spaces[0], owner_vehicle,
                  reservation_id=reservation["id"])
    ok(entry, 201)
    listed = ok(api.get(f"{PREFIX}/reservations", headers=auth(owner["token"]))).json()
    assert {item["id"]: item["status"] for item in listed}[reservation["id"]] == "completed"

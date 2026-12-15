"""Reservation create, confirm, cancel and lazy expiration."""

from datetime import timedelta
from decimal import Decimal

import pytest

from tests.integration.support import (
    PREFIX, auth, create_parking, create_user, create_vehicle, ok, reserve, set_fields, utc_now,
)

pytestmark = pytest.mark.integration


def test_reservation_is_created_confirmed_and_cancelled(api, backend, staff):
    parking = create_parking(api, staff, spaces=2)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)

    created = ok(reserve(api, owner["token"], parking, parking.spaces[0], vehicle, hours=2), 201).json()
    assert created["status"] == "pending"
    # reservation_rate 1000 + 2 billed hours at 3500/h.
    assert Decimal(str(created["estimated_total"])) == Decimal("8000")

    confirmed = ok(api.post(f"{PREFIX}/reservations/{created['id']}/confirm", headers=auth(owner["token"]))).json()
    assert confirmed["status"] == "confirmed"

    cancelled = ok(api.post(f"{PREFIX}/reservations/{created['id']}/cancel", headers=auth(owner["token"]))).json()
    assert cancelled["status"] == "cancelled"
    # Cancelling twice finds nothing to cancel.
    assert api.post(f"{PREFIX}/reservations/{created['id']}/cancel", headers=auth(owner["token"])).status_code == 404


def test_only_the_owner_confirms_and_only_pending_reservations(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    owner = create_user(api)
    intruder = create_user(api)
    vehicle = create_vehicle(api, owner)
    created = ok(reserve(api, owner["token"], parking, parking.spaces[0], vehicle), 201).json()

    assert api.post(f"{PREFIX}/reservations/{created['id']}/confirm", headers=auth(intruder["token"])).status_code == 404
    ok(api.post(f"{PREFIX}/reservations/{created['id']}/confirm", headers=auth(owner["token"])))
    assert api.post(f"{PREFIX}/reservations/{created['id']}/confirm", headers=auth(owner["token"])).status_code == 404


def test_reservation_must_start_in_the_future(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    response = reserve(api, owner["token"], parking, parking.spaces[0], vehicle, start=utc_now() - timedelta(minutes=5))
    assert response.status_code == 422


def test_unconfirmed_reservation_expires_after_the_grace_period(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    created = ok(reserve(api, owner["token"], parking, parking.spaces[0], vehicle,
                         start=utc_now() + timedelta(minutes=5), hours=1), 201).json()

    # Move the window into the past: the 15-minute confirm grace has run out.
    past = utc_now() - timedelta(minutes=40)
    set_fields(backend, "reservations", created["id"], starts_at=past, ends_at=past + timedelta(hours=1))

    listed = ok(api.get(f"{PREFIX}/reservations", headers=auth(owner["token"]))).json()
    assert {item["id"]: item["status"] for item in listed}[created["id"]] == "expired"
    assert api.post(f"{PREFIX}/reservations/{created['id']}/confirm", headers=auth(owner["token"])).status_code == 404

"""Reservation create, confirm, cancel with reason, and the outcome: completed, no_show (S2, S27)."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.services.reservationservice.reservation_sweeper import SWEEP_LOCK_KEY, sweep_reservations
from tests.integration.support import (
    PREFIX, auth, create_parking, create_user, create_vehicle, enter, ok, redis_client, reserve, set_fields, utc_now,
)

pytestmark = pytest.mark.integration

REASON = {"reason": "Cambio de planes"}


def cancel(api, token, reservation_id, body=REASON):
    return api.post(f"{PREFIX}/reservations/{reservation_id}/cancel", headers=auth(token), json=body)


def run_sweeper(api, backend):
    # The lifespan sweeper may hold the Redis lock for half an interval; release it so this sweep runs.
    redis_client().delete(SWEEP_LOCK_KEY)
    return api.portal.call(sweep_reservations, api.app.state.backend, api.app.state.redis_cache)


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

    cancelled = ok(cancel(api, owner["token"], created["id"])).json()
    assert cancelled["status"] == "cancelled"
    # Cancelling twice finds nothing to cancel.
    assert cancel(api, owner["token"], created["id"]).status_code == 404


def test_owner_cancel_records_who_when_and_why(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    created = ok(reserve(api, owner["token"], parking, parking.spaces[0], vehicle), 201).json()

    cancelled = ok(cancel(api, owner["token"], created["id"])).json()

    assert cancelled["cancelled_by"] == owner["id"]
    assert cancelled["cancellation_reason"] == "Cambio de planes"
    assert cancelled["cancelled_at"] is not None
    assert cancelled["resolved_at"] is None


def test_manager_cancel_records_the_manager_as_canceller(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    created = ok(reserve(api, owner["token"], parking, parking.spaces[0], vehicle), 201).json()

    cancelled = ok(cancel(api, staff["manager"], created["id"], {"reason": "Espacio fuera de servicio"})).json()

    assert cancelled["cancelled_by"] not in (None, owner["id"])
    assert cancelled["cancellation_reason"] == "Espacio fuera de servicio"


def test_other_users_cannot_cancel_and_reason_is_required(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    owner = create_user(api)
    intruder = create_user(api)
    vehicle = create_vehicle(api, owner)
    created = ok(reserve(api, owner["token"], parking, parking.spaces[0], vehicle), 201).json()

    assert cancel(api, intruder["token"], created["id"]).status_code == 404
    assert cancel(api, owner["token"], created["id"], {"reason": "no"}).status_code == 422
    assert cancel(api, owner["token"], created["id"], {}).status_code == 422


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


def test_unconfirmed_reservation_becomes_no_show_after_the_grace_period(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    created = ok(reserve(api, owner["token"], parking, parking.spaces[0], vehicle,
                         start=utc_now() + timedelta(minutes=5), hours=1), 201).json()

    # Move the window into the past: the 15-minute confirm grace has run out.
    past = utc_now() - timedelta(minutes=40)
    set_fields(backend, "reservations", created["id"], starts_at=past, ends_at=past + timedelta(hours=1))

    listed = ok(api.get(f"{PREFIX}/reservations", headers=auth(owner["token"]))).json()
    assert {item["id"]: item["status"] for item in listed}[created["id"]] == "no_show"
    assert api.post(f"{PREFIX}/reservations/{created['id']}/confirm", headers=auth(owner["token"])).status_code == 404


def test_sweeper_marks_a_confirmed_reservation_past_ends_at_as_no_show(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    created = ok(reserve(api, owner["token"], parking, parking.spaces[0], vehicle,
                         start=utc_now() + timedelta(minutes=5), hours=1), 201).json()
    ok(api.post(f"{PREFIX}/reservations/{created['id']}/confirm", headers=auth(owner["token"])))
    set_fields(backend, "reservations", created["id"],
               starts_at=utc_now() - timedelta(minutes=61), ends_at=utc_now() - timedelta(minutes=1))

    resolved = run_sweeper(api, backend)
    assert created["id"] in {item["id"] for item in resolved}
    assert run_sweeper(api, backend) == []  # a second sweep changes nothing

    listed = ok(api.get(f"{PREFIX}/reservations", headers=auth(owner["token"]))).json()
    item = next(item for item in listed if item["id"] == created["id"])
    assert item["status"] == "no_show"
    assert item["resolved_at"] is not None
    assert cancel(api, owner["token"], created["id"]).status_code == 404


def test_used_reservation_is_completed_with_its_session(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    created = ok(reserve(api, owner["token"], parking, parking.spaces[0], vehicle,
                         start=utc_now() + timedelta(minutes=2), hours=1), 201).json()

    session = ok(enter(api, owner["token"], parking, parking.spaces[0], vehicle,
                       reservation_id=created["id"]), 201).json()

    listed = ok(api.get(f"{PREFIX}/reservations", headers=auth(owner["token"]))).json()
    item = next(item for item in listed if item["id"] == created["id"])
    assert item["status"] == "completed"
    assert item["session_id"] == session["id"]
    assert item["resolved_at"] is not None

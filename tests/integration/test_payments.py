"""Payments of closed sessions (MongoDB only; PostgreSQL answers 501)."""

from decimal import Decimal

import pytest

from tests.integration.support import (
    PREFIX, auth, count_rows, create_parking, create_user, create_vehicle, enter, exit_session, idem_key, ok,
    redis_client,
)

pytestmark = pytest.mark.integration


def _closed_session(api, staff, parking, owner, vehicle):
    session = ok(enter(api, owner["token"], parking, parking.spaces[0], vehicle), 201).json()
    return ok(exit_session(api, owner["token"], session["id"])).json()


def _pay(api, owner, session, key=None, method="cash"):
    return api.post(f"{PREFIX}/sessions/{session['id']}/payments", headers=auth(owner["token"]),
                    json={"method": method, "idempotency_key": key or idem_key()})


def test_payment_registers_the_exact_session_total(api, backend, staff):
    parking = create_parking(api, staff, spaces=1, hourly="3500.00")
    owner = create_user(api)
    session = _closed_session(api, staff, parking, owner, create_vehicle(api, owner))

    if backend == "postgresql":
        assert _pay(api, owner, session).status_code == 501
        return

    paid = ok(_pay(api, owner, session, method="card"), 201).json()
    assert paid["status"] == "paid"
    assert paid["method"] == "card"
    # One minute of stay is billed as one hour block at 3500.
    assert Decimal(str(paid["amount"])) == Decimal(str(session["total_amount"])) == Decimal("3500.00")

    refreshed = ok(api.get(f"{PREFIX}/sessions", headers=auth(staff["admin"]),
                           params={"parking_id": parking.id})).json()
    assert {item["id"]: item["payment_status"] for item in refreshed}[session["id"]] == "paid"
    listed = ok(api.get(f"{PREFIX}/sessions/{session['id']}/payments", headers=auth(owner["token"]))).json()
    assert [payment["id"] for payment in listed] == [paid["id"]]


def test_active_or_already_paid_sessions_are_rejected_without_extra_rows(api, backend, staff):
    parking = create_parking(api, staff, spaces=2)
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    active = ok(enter(api, owner["token"], parking, parking.spaces[0], vehicle), 201).json()

    if backend == "postgresql":
        assert _pay(api, owner, active).status_code == 501
        return

    assert _pay(api, owner, active).status_code == 409  # session still active
    assert count_rows(backend, "payments", session_id=active["id"]) == 0

    ok(exit_session(api, owner["token"], active["id"]))
    ok(_pay(api, owner, active), 201)
    assert _pay(api, owner, active).status_code == 409  # already paid
    assert count_rows(backend, "payments", session_id=active["id"]) == 1


def test_reused_idempotency_key_is_rejected_before_any_write(api, backend, staff):
    parking = create_parking(api, staff, spaces=2)
    owner = create_user(api)
    first = _closed_session(api, staff, parking, owner, create_vehicle(api, owner))
    if backend == "postgresql":
        assert _pay(api, owner, first).status_code == 501
        return
    second_vehicle = create_vehicle(api, owner)
    second = ok(enter(api, owner["token"], parking, parking.spaces[1], second_vehicle), 201).json()
    ok(exit_session(api, owner["token"], second["id"]))

    key = idem_key()
    ok(_pay(api, owner, first, key=key), 201)
    rejected = _pay(api, owner, second, key=key)

    assert rejected.status_code == 409
    assert count_rows(backend, "payments", session_id=second["id"]) == 0
    assert count_rows(backend, "payments", session_id=first["id"]) == 1
    refreshed = ok(api.get(f"{PREFIX}/sessions", headers=auth(staff["admin"]),
                           params={"parking_id": parking.id})).json()
    assert {item["id"]: item["payment_status"] for item in refreshed}[second["id"]] == "pending"


def test_payment_idempotency_key_is_claimed_in_redis_with_ttl(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    owner = create_user(api)
    session = _closed_session(api, staff, parking, owner, create_vehicle(api, owner))
    key = idem_key()
    if backend == "postgresql":
        assert _pay(api, owner, session, key=key).status_code == 501
        return

    ok(_pay(api, owner, session, key=key), 201)

    ttl = redis_client().ttl(f"smartpark:idempotency:payment:{key}")
    assert 86000 < ttl <= 86400  # REDIS_IDEMPOTENCY_TTL_SECONDS


def test_retry_with_the_same_key_returns_the_original_payment_with_200(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    owner = create_user(api)
    session = _closed_session(api, staff, parking, owner, create_vehicle(api, owner))
    key = idem_key()
    if backend == "postgresql":
        assert _pay(api, owner, session, key=key).status_code == 501
        return

    original = ok(_pay(api, owner, session, key=key), 201).json()
    retry = _pay(api, owner, session, key=key)

    assert retry.status_code == 200
    assert retry.json()["id"] == original["id"]
    assert count_rows(backend, "payments", session_id=session["id"]) == 1

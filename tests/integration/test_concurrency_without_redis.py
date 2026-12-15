"""Overlapping reservations with Redis disabled: the database alone must pick one winner per slot."""

import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import partial

import pytest
from bson import ObjectId

from tests.integration.support import (
    _mongo, configure, count_rows, create_parking, create_user, create_vehicle, ok, reserve, run_concurrently,
    utc_now,
)

pytestmark = pytest.mark.integration

CONTENDERS = 8
SLOTS = 10  # one round can pass by luck


@pytest.fixture(scope="module")
def api(backend):
    """Overrides the shared fixture: same app, REDIS_ENABLED=false."""
    from fastapi.testclient import TestClient

    from app.main import app

    previous = os.environ["REDIS_ENABLED"]
    os.environ["REDIS_ENABLED"] = "false"
    try:
        configure(backend)
        with TestClient(app) as client:
            assert app.state.redis_cache is None
            yield client
    finally:
        os.environ["REDIS_ENABLED"] = previous


def test_overlapping_reservations_yield_one_winner_per_slot(api, backend, staff):
    parking = create_parking(api, staff, spaces=SLOTS)
    owners = [create_user(api) for _ in range(CONTENDERS)]
    vehicles = [create_vehicle(api, owner) for owner in owners]
    start = utc_now() + timedelta(hours=2)

    for space_id in parking.spaces:
        # Shifted starts: the windows overlap without being identical.
        responses = run_concurrently([
            partial(reserve, api, owner["token"], parking, space_id, vehicle, start=start + timedelta(minutes=index))
            for index, (owner, vehicle) in enumerate(zip(owners, vehicles))
        ])
        assert Counter(response.status_code for response in responses) == {201: 1, 409: CONTENDERS - 1}
        assert count_rows(backend, "reservations", space_id=space_id) == 1


def test_simultaneous_reservations_for_different_hours_all_succeed(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    space_id = parking.spaces[0]
    owners = [create_user(api) for _ in range(CONTENDERS)]
    vehicles = [create_vehicle(api, owner) for owner in owners]
    start = utc_now() + timedelta(hours=2)

    responses = run_concurrently([
        partial(reserve, api, owner["token"], parking, space_id, vehicle, start=start + timedelta(hours=index), hours=1)
        for index, (owner, vehicle) in enumerate(zip(owners, vehicles))
    ])

    assert Counter(response.status_code for response in responses) == {201: CONTENDERS}


def test_a_lock_left_by_a_crashed_process_is_taken_over_once_expired(api, backend, staff):
    if backend != "mongodb":
        pytest.skip("PostgreSQL releases its advisory lock with the transaction")
    parking = create_parking(api, staff, spaces=1)
    space_id = parking.spaces[0]
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    _mongo()["space_locks"].insert_one({
        "_id": ObjectId(space_id), "token": ObjectId(),
        "expires_at": datetime.now(timezone.utc) - timedelta(seconds=1),
    })

    ok(reserve(api, owner["token"], parking, space_id, vehicle), 201)
    assert _mongo()["space_locks"].count_documents({"_id": ObjectId(space_id)}) == 0

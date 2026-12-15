"""Incompatible operations fired at the same time: exactly one may win."""

from collections import Counter
from functools import partial

import pytest

from tests.integration.support import (
    count_rows, create_parking, create_user, create_vehicle, enter, reserve, run_concurrently, utc_now,
)
from datetime import timedelta

pytestmark = pytest.mark.integration

CONTENDERS = 8


def test_concurrent_reservations_for_the_same_slot_yield_one_winner(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    space_id = parking.spaces[0]
    owners = [create_user(api) for _ in range(CONTENDERS)]
    vehicles = [create_vehicle(api, owner) for owner in owners]
    start = utc_now() + timedelta(hours=2)

    calls = [partial(reserve, api, owner["token"], parking, space_id, vehicle, start=start)
             for owner, vehicle in zip(owners, vehicles)]
    responses = run_concurrently(calls)

    assert Counter(response.status_code for response in responses) == {201: 1, 409: CONTENDERS - 1}
    assert count_rows(backend, "reservations", space_id=space_id) == 1


def test_concurrent_entries_into_one_space_yield_one_session(api, backend, staff):
    parking = create_parking(api, staff, spaces=1)
    space_id = parking.spaces[0]
    owners = [create_user(api) for _ in range(CONTENDERS)]
    vehicles = [create_vehicle(api, owner) for owner in owners]

    calls = [partial(enter, api, owner["token"], parking, space_id, vehicle)
             for owner, vehicle in zip(owners, vehicles)]
    responses = run_concurrently(calls)

    assert Counter(response.status_code for response in responses) == {201: 1, 409: CONTENDERS - 1}
    assert count_rows(backend, "parking_sessions", space_id=space_id) == 1

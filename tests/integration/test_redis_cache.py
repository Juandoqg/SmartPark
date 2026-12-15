"""Redis: availability cache hit and invalidation, report cache key and TTL."""

import json

import pytest

from tests.integration.support import (
    PREFIX, auth, available_count, create_parking, create_user, create_vehicle, enter, exit_session, ok,
    redis_client, set_fields,
)

pytestmark = pytest.mark.integration


def test_availability_is_served_from_cache_until_an_entry_invalidates_it(api, backend, staff):
    parking = create_parking(api, staff, spaces=3)
    key = f"smartpark:availability:{parking.id}:all"
    redis = redis_client()
    assert available_count(api, staff, parking) == 3
    assert 0 < redis.ttl(key) <= 30  # REDIS_AVAILABILITY_TTL_SECONDS

    # Change the database behind the cache: the cached answer must still be served.
    set_fields(backend, "parking_spaces", parking.spaces[2], status="out_of_service")
    assert available_count(api, staff, parking) == 3

    # An entry invalidates the parking's availability keys, so the next read is fresh.
    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    ok(enter(api, owner["token"], parking, parking.spaces[0], vehicle), 201)
    assert redis.exists(key) == 0
    assert available_count(api, staff, parking) == 1  # s1 free, s2 out of service, s0 occupied


def test_report_results_are_cached_with_ttl_and_bounded_staleness(api, backend, staff):
    if backend != "mongodb":
        pytest.skip("reports are MongoDB-only; PostgreSQL answers 501 (see test_reports)")
    parking = create_parking(api, staff, spaces=2)
    url = f"{PREFIX}/reports/occupancy"
    key = "smartpark:report:occupancy:" + json.dumps({"parking_id": parking.id}, sort_keys=True, separators=(",", ":"))
    redis = redis_client()

    first = ok(api.get(url, headers=auth(staff["admin"]), params={"parking_id": parking.id})).json()
    assert first[0]["occupancy_rate"] == 0
    assert 0 < redis.ttl(key) <= 60  # REDIS_REPORT_TTL_SECONDS

    owner = create_user(api)
    vehicle = create_vehicle(api, owner)
    session = ok(enter(api, owner["token"], parking, parking.spaces[0], vehicle), 201).json()
    # Within the TTL the stored payload is returned, even though the database changed.
    cached = ok(api.get(url, headers=auth(staff["admin"]), params={"parking_id": parking.id})).json()
    assert cached[0]["occupancy_rate"] == 0

    # Once the entry expires from Redis, the report is recomputed from MongoDB.
    redis.delete(key)
    fresh = ok(api.get(url, headers=auth(staff["admin"]), params={"parking_id": parking.id})).json()
    assert fresh[0]["occupancy_rate"] == 50.0
    assert ok(exit_session(api, owner["token"], session["id"])).json()["status"] == "completed"

"""Alerts fall back to MongoDB when the Redis alert ZSETs are empty (MongoDB only; PostgreSQL answers 501)."""

from datetime import timedelta

import pytest

from app.database.redis_cache import ALERT_RESERVATIONS_ZSET, ALERT_SESSIONS_ZSET
from tests.integration.support import (
    PREFIX, auth, create_parking, create_user, create_vehicle, enter, ok, redis_client, reserve, set_fields,
    utc_now,
)

pytestmark = pytest.mark.integration


def test_alerts_fall_back_to_mongo_when_the_redis_zsets_are_flushed(api, backend, staff):
    parking = create_parking(api, staff, spaces=2)
    owner = create_user(api)
    manager = staff["manager"]
    if backend == "postgresql":
        assert api.get(f"{PREFIX}/alerts/reservations-expiring", headers=auth(manager)).status_code == 501
        return

    vehicle = create_vehicle(api, owner)
    reservation = ok(reserve(api, owner["token"], parking, parking.spaces[0], vehicle,
                             start=utc_now() + timedelta(minutes=10), hours=1), 201).json()
    session = ok(enter(api, owner["token"], parking, parking.spaces[1], create_vehicle(api, owner)), 201).json()
    set_fields(backend, "parking_sessions", session["id"], entry_at=utc_now() - timedelta(minutes=300))

    redis_client().delete(ALERT_RESERVATIONS_ZSET, ALERT_SESSIONS_ZSET)

    expiring = ok(api.get(f"{PREFIX}/alerts/reservations-expiring", headers=auth(manager),
                          params={"within_minutes": 30})).json()
    long_sessions = ok(api.get(f"{PREFIX}/alerts/long-sessions", headers=auth(manager),
                               params={"over_minutes": 240})).json()

    assert [item["reservation_id"] for item in expiring] == [reservation["id"]]
    assert [item["session_id"] for item in long_sessions] == [session["id"]]

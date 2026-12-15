from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from app.config.settings import settings
from app.database.redis_cache import ALERT_RESERVATIONS_ZSET, ALERT_SESSIONS_ZSET
from app.services.alertservice import alert_service_impl
from app.services.alertservice.alert_errors import AlertError
from app.services.alertservice.alert_service_impl import AlertServiceImpl

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
GRACE = 15  # RESERVATION_CONFIRM_GRACE_MINUTES default


class FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    monkeypatch.setattr(alert_service_impl, "datetime", FrozenDatetime, raising=False)
    monkeypatch.setattr(settings, "RESERVATION_CONFIRM_GRACE_MINUTES", GRACE)


def reservation_doc(reservation_id="r1", starts_at=NOW + timedelta(minutes=10)):
    return {"id": reservation_id, "parking_id": "p1", "space_id": "s1", "user_id": "u1", "starts_at": starts_at}


def session_doc(session_id="ses1", entry_at=NOW - timedelta(minutes=300)):
    return {"id": session_id, "parking_id": "p1", "space_id": "s1", "vehicle_id": "v1", "user_id": "u1",
            "entry_at": entry_at}


@pytest.mark.asyncio
async def test_reservations_expiring_uses_redis_deadline_window_and_hydrates_ids():
    repository = AsyncMock()
    repository.find_pending_reservations_by_ids.return_value = [reservation_doc()]
    cache = AsyncMock()
    cache.due_between.return_value = ["r1"]
    service = AlertServiceImpl(repository, cache=cache)

    result = await service.reservations_expiring(30)

    cache.due_between.assert_awaited_once_with(ALERT_RESERVATIONS_ZSET, NOW.timestamp(),
                                               (NOW + timedelta(minutes=30)).timestamp())
    repository.find_pending_reservations_by_ids.assert_awaited_once_with(["r1"])
    repository.find_pending_reservations_starting_between.assert_not_awaited()
    assert result == [{
        "reservation_id": "r1", "parking_id": "p1", "space_id": "s1", "user_id": "u1",
        "starts_at": NOW + timedelta(minutes=10), "confirm_deadline": NOW + timedelta(minutes=10 + GRACE),
        "minutes_remaining": 25,
    }]


@pytest.mark.asyncio
async def test_reservations_expiring_without_cache_converts_deadline_window_to_start_window():
    repository = AsyncMock()
    repository.find_pending_reservations_starting_between.return_value = [reservation_doc()]
    service = AlertServiceImpl(repository)

    result = await service.reservations_expiring(30)

    repository.find_pending_reservations_starting_between.assert_awaited_once_with(
        NOW - timedelta(minutes=GRACE), NOW + timedelta(minutes=30 - GRACE))
    repository.find_pending_reservations_by_ids.assert_not_awaited()
    assert result[0]["minutes_remaining"] == 25


@pytest.mark.asyncio
async def test_reservations_expiring_falls_back_to_mongo_when_redis_fails():
    repository = AsyncMock()
    repository.find_pending_reservations_starting_between.return_value = []
    cache = AsyncMock()
    cache.due_between.return_value = None
    service = AlertServiceImpl(repository, cache=cache)

    result = await service.reservations_expiring(30)

    assert result == []
    repository.find_pending_reservations_starting_between.assert_awaited_once_with(
        NOW - timedelta(minutes=GRACE), NOW + timedelta(minutes=30 - GRACE))
    repository.find_pending_reservations_by_ids.assert_not_awaited()


@pytest.mark.asyncio
async def test_reservations_expiring_falls_back_to_mongo_when_redis_has_no_members():
    repository = AsyncMock()
    repository.find_pending_reservations_starting_between.return_value = [reservation_doc()]
    cache = AsyncMock()
    cache.due_between.return_value = []
    service = AlertServiceImpl(repository, cache=cache)

    result = await service.reservations_expiring(30)

    repository.find_pending_reservations_starting_between.assert_awaited_once_with(
        NOW - timedelta(minutes=GRACE), NOW + timedelta(minutes=30 - GRACE))
    repository.find_pending_reservations_by_ids.assert_not_awaited()
    assert [item["reservation_id"] for item in result] == ["r1"]


@pytest.mark.asyncio
async def test_reservations_expiring_deduplicates_repeated_ids():
    repository = AsyncMock()
    repository.find_pending_reservations_by_ids.return_value = [reservation_doc("r1"), reservation_doc("r1")]
    cache = AsyncMock()
    cache.due_between.return_value = ["r1", "r1"]
    service = AlertServiceImpl(repository, cache=cache)

    result = await service.reservations_expiring(30)

    assert [item["reservation_id"] for item in result] == ["r1"]


@pytest.mark.asyncio
async def test_long_sessions_falls_back_to_mongo_when_redis_has_no_members():
    repository = AsyncMock()
    repository.find_active_sessions_entered_before.return_value = [session_doc()]
    cache = AsyncMock()
    cache.due_between.return_value = []
    service = AlertServiceImpl(repository, cache=cache)

    result = await service.long_sessions(240)

    repository.find_active_sessions_entered_before.assert_awaited_once_with(NOW - timedelta(minutes=240))
    repository.find_active_sessions_by_ids.assert_not_awaited()
    assert [item["session_id"] for item in result] == ["ses1"]


@pytest.mark.asyncio
async def test_long_sessions_uses_redis_entry_threshold_and_hydrates_ids():
    repository = AsyncMock()
    repository.find_active_sessions_by_ids.return_value = [session_doc()]
    cache = AsyncMock()
    cache.due_between.return_value = ["ses1"]
    service = AlertServiceImpl(repository, cache=cache)

    result = await service.long_sessions(240)

    cache.due_between.assert_awaited_once_with(ALERT_SESSIONS_ZSET, float("-inf"),
                                               (NOW - timedelta(minutes=240)).timestamp())
    repository.find_active_sessions_by_ids.assert_awaited_once_with(["ses1"])
    repository.find_active_sessions_entered_before.assert_not_awaited()
    assert result == [{
        "session_id": "ses1", "parking_id": "p1", "space_id": "s1", "vehicle_id": "v1", "user_id": "u1",
        "entry_at": NOW - timedelta(minutes=300), "duration_minutes": 300,
    }]


@pytest.mark.asyncio
async def test_long_sessions_without_cache_uses_mongo_entry_threshold():
    repository = AsyncMock()
    repository.find_active_sessions_entered_before.return_value = [session_doc()]
    service = AlertServiceImpl(repository)

    result = await service.long_sessions(240)

    repository.find_active_sessions_entered_before.assert_awaited_once_with(NOW - timedelta(minutes=240))
    assert result[0]["duration_minutes"] == 300


@pytest.mark.asyncio
async def test_long_sessions_falls_back_to_mongo_when_redis_fails():
    repository = AsyncMock()
    repository.find_active_sessions_entered_before.return_value = []
    cache = AsyncMock()
    cache.due_between.return_value = None
    service = AlertServiceImpl(repository, cache=cache)

    assert await service.long_sessions(240) == []
    repository.find_active_sessions_entered_before.assert_awaited_once_with(NOW - timedelta(minutes=240))
    repository.find_active_sessions_by_ids.assert_not_awaited()


@pytest.mark.asyncio
async def test_alerts_are_unavailable_without_an_alert_repository():
    service = AlertServiceImpl(None)

    with pytest.raises(AlertError) as expiring_error:
        await service.reservations_expiring(30)
    with pytest.raises(AlertError) as sessions_error:
        await service.long_sessions(240)

    assert expiring_error.value.status_code == 501
    assert sessions_error.value.status_code == 501

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.config.settings import settings
from app.database.redis_cache import ALERT_RESERVATIONS_ZSET
from app.services.reservationservice.reservation_sweeper import (
    SWEEP_LOCK_KEY, start_reservation_sweeper, sweep_reservations,
)


class FakeCache:
    """Redis stand-in whose lock is claimed only once, like SET NX."""

    def __init__(self):
        self.locks = set()
        self.untracked = []

    async def acquire_lock(self, key, ttl_seconds):
        if key in self.locks:
            return False
        self.locks.add(key)
        return True

    async def acquire_space_lock(self, space_id, operation_id, ttl_seconds):
        return True

    async def release_space_lock(self, space_id, operation_id):
        return None

    async def untrack(self, zset, member):
        self.untracked.append((zset, member))

    async def invalidate_parking_spaces(self, parking_id):
        return None


def make_backend(no_shows):
    reservations = AsyncMock()
    reservations.resolve_no_shows.return_value = no_shows
    spaces = AsyncMock()
    spaces.sync_reserved.return_value = []
    events = AsyncMock()
    return SimpleNamespace(
        reservation_repository=reservations, parking_space_repository=spaces, vehicle_repository=AsyncMock(),
        tariff_repository=AsyncMock(), event_repository=events,
    )


NO_SHOWS = [{"id": "r1", "parking_id": "p1", "user_id": "u1"}, {"id": "r2", "parking_id": "p2", "user_id": "u2"}]


@pytest.mark.asyncio
async def test_sweep_resolves_no_shows_untracks_records_events_and_syncs_spaces():
    backend = make_backend(NO_SHOWS)
    cache = FakeCache()

    resolved = await sweep_reservations(backend, cache)

    assert resolved == NO_SHOWS
    backend.reservation_repository.resolve_no_shows.assert_awaited_once()
    assert cache.untracked == [(ALERT_RESERVATIONS_ZSET, "r1"), (ALERT_RESERVATIONS_ZSET, "r2")]
    types = [call.args[0]["type"] for call in backend.event_repository.record.await_args_list]
    assert types == ["reservation.no_show", "reservation.no_show"]
    synced = {call.args[0] for call in backend.parking_space_repository.sync_reserved.await_args_list}
    assert synced == {"p1", "p2"}


@pytest.mark.asyncio
async def test_lock_prevents_a_second_instance_from_sweeping_the_same_tick():
    backend = make_backend(NO_SHOWS)
    cache = FakeCache()

    first = await sweep_reservations(backend, cache)
    second = await sweep_reservations(backend, cache)

    assert first == NO_SHOWS
    assert second == []
    assert backend.reservation_repository.resolve_no_shows.await_count == 1
    assert SWEEP_LOCK_KEY in cache.locks


@pytest.mark.asyncio
async def test_sweep_works_without_redis():
    backend = make_backend(NO_SHOWS)

    resolved = await sweep_reservations(backend, None)

    assert resolved == NO_SHOWS
    assert backend.reservation_repository.resolve_no_shows.await_count == 1
    assert backend.event_repository.record.await_count == 2


@pytest.mark.asyncio
async def test_interval_zero_disables_the_sweeper(monkeypatch):
    monkeypatch.setattr(settings, "RESERVATION_SWEEP_INTERVAL_SECONDS", 0)
    app = SimpleNamespace(state=SimpleNamespace(backend=make_backend([]), redis_cache=None))

    assert start_reservation_sweeper(app) is None


@pytest.mark.asyncio
async def test_sweeper_task_survives_a_failing_sweep_and_is_cancelled_cleanly(monkeypatch):
    monkeypatch.setattr(settings, "RESERVATION_SWEEP_INTERVAL_SECONDS", 0.01)
    backend = make_backend([])
    backend.reservation_repository.resolve_no_shows.side_effect = [RuntimeError("db down"), []]
    app = SimpleNamespace(state=SimpleNamespace(backend=backend, redis_cache=None))

    task = start_reservation_sweeper(app)
    await asyncio.sleep(0.1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert backend.reservation_repository.resolve_no_shows.await_count >= 2

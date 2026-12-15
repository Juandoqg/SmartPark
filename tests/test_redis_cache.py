from fnmatch import fnmatch

import pytest

from app.database.redis_cache import REPORT_CACHE_PREFIX, RedisCache


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.set_calls = []
        self.eval_calls = []

    async def get(self, key):
        return self.values.get(key)

    async def set(self, key, value, ex=None, nx=False):
        self.set_calls.append({"key": key, "value": value, "ex": ex, "nx": nx})
        if nx and key in self.values:
            return None
        self.values[key] = value
        return True

    async def scan_iter(self, match):
        for key in list(self.values):
            if fnmatch(key, match):
                yield key

    async def delete(self, *keys):
        for key in keys:
            self.values.pop(key, None)
        return len(keys)

    async def eval(self, script, number_of_keys, *args):
        self.eval_calls.append((script, number_of_keys, args))
        return 1

    async def aclose(self):
        return None


class BrokenRedis:
    async def get(self, key):
        raise RuntimeError("Redis caído")

    async def set(self, *args, **kwargs):
        raise RuntimeError("Redis caído")

    async def scan_iter(self, match):
        raise RuntimeError("Redis caído")
        yield  # pragma: no cover


@pytest.mark.asyncio
async def test_set_and_get_json_use_the_requested_ttl():
    client = FakeRedis()
    cache = RedisCache(client)

    await cache.set_json("smartpark:test", {"a": 1}, ttl_seconds=30)

    assert await cache.get_json("smartpark:test") == {"a": 1}
    assert client.set_calls[0]["ex"] == 30


@pytest.mark.asyncio
async def test_json_cache_is_best_effort_when_redis_fails():
    cache = RedisCache(BrokenRedis())

    assert await cache.get_json("smartpark:test") is None
    await cache.set_json("smartpark:test", {"a": 1}, ttl_seconds=30)


@pytest.mark.asyncio
async def test_report_key_is_stable_and_depends_on_every_filter():
    first = RedisCache.report_key("peak-hours", {"parking_id": "a", "date_from": None})
    reordered = RedisCache.report_key("peak-hours", {"date_from": None, "parking_id": "a"})
    other_parking = RedisCache.report_key("peak-hours", {"parking_id": "b", "date_from": None})

    assert first == reordered
    assert first != other_parking
    assert first.startswith(f"{REPORT_CACHE_PREFIX}peak-hours:")


@pytest.mark.asyncio
async def test_report_cache_uses_ttl_and_nx_for_idempotent_writes():
    client = FakeRedis()
    cache = RedisCache(client)

    first = await cache.set_report_cache("sessions", {"parking_id": "a"}, [{"id": 1}], 45)
    second = await cache.set_report_cache("sessions", {"parking_id": "a"}, [{"id": 2}], 45)

    assert first is True
    assert second is False
    assert await cache.get_report_cache("sessions", {"parking_id": "a"}) == [{"id": 1}]
    assert all(call["nx"] is True and call["ex"] == 45 for call in client.set_calls)


@pytest.mark.asyncio
async def test_report_cache_returns_none_on_miss():
    cache = RedisCache(FakeRedis())

    assert await cache.get_report_cache("comparison", {"parking_id": "a"}) is None


@pytest.mark.asyncio
async def test_invalidate_report_cache_can_target_one_report_or_all():
    client = FakeRedis()
    cache = RedisCache(client)
    await cache.set_report_cache("sessions", {"parking_id": "a"}, [1], 10)
    await cache.set_report_cache("peak-hours", {"parking_id": "a"}, [2], 10)

    await cache.invalidate_report_cache("sessions")
    assert await cache.get_report_cache("sessions", {"parking_id": "a"}) is None
    assert await cache.get_report_cache("peak-hours", {"parking_id": "a"}) == [2]

    await cache.invalidate_report_cache()
    assert await cache.get_report_cache("peak-hours", {"parking_id": "a"}) is None


@pytest.mark.asyncio
async def test_invalidating_availability_does_not_touch_report_cache():
    client = FakeRedis()
    cache = RedisCache(client)
    await cache.set_json("smartpark:availability:p1:all", {"spaces": []}, ttl_seconds=60)
    await cache.set_report_cache("sessions", {"parking_id": "p1"}, [1], 60)

    await cache.invalidate_parking_spaces("p1")

    assert await cache.get_json("smartpark:availability:p1:all") is None
    assert await cache.get_report_cache("sessions", {"parking_id": "p1"}) == [1]


@pytest.mark.asyncio
async def test_existing_space_lock_methods_keep_working():
    client = FakeRedis()
    cache = RedisCache(client)

    assert await cache.acquire_space_lock("space-1", "operation-1", 15) is True
    await cache.release_space_lock("space-1", "operation-1")

    assert client.set_calls[0]["nx"] is True
    assert client.set_calls[0]["ex"] == 15
    assert client.eval_calls[0][2] == ("smartpark:space-lock:space-1", "operation-1")

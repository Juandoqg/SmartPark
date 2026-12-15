import hashlib
import json
import logging

from app.config.settings import settings

logger = logging.getLogger(__name__)
REPORT_CACHE_PREFIX = "smartpark:reports:"


class RedisCache:
    """Best-effort Redis cache; MongoDB/PostgreSQL remain the source of truth."""

    def __init__(self, client):
        self.client = client

    @classmethod
    async def connect(cls):
        from redis.asyncio import Redis

        client = Redis.from_url(settings.REDIS_URL, decode_responses=True)
        await client.ping()
        return cls(client)

    async def get_json(self, key: str):
        try:
            value = await self.client.get(key)
            return json.loads(value) if value is not None else None
        except Exception:
            logger.exception("Redis cache read failed for %s", key)
            return None

    async def set_json(self, key: str, value, ttl_seconds: int):
        try:
            await self.client.set(key, json.dumps(value, default=str), ex=ttl_seconds)
        except Exception:
            logger.exception("Redis cache write failed for %s", key)

    @staticmethod
    def report_key(report: str, params: dict | None = None) -> str:
        """Deterministic key so identical report requests reuse (are idempotent on) the cache."""
        canonical = json.dumps(params or {}, sort_keys=True, separators=(",", ":"), default=str)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return f"{REPORT_CACHE_PREFIX}{report}:{digest}"

    async def get_report_cache(self, report: str, params: dict | None = None):
        return await self.get_json(self.report_key(report, params))

    async def set_report_cache(
        self, report: str, params: dict | None, value, ttl_seconds: int
    ) -> bool:
        """Cache a report with a TTL; NX keeps concurrent/repeated writes idempotent."""
        key = self.report_key(report, params)
        try:
            stored = await self.client.set(
                key, json.dumps(value, default=str), ex=ttl_seconds, nx=True
            )
            return bool(stored)
        except Exception:
            logger.exception("Redis report cache write failed for %s", report)
            return False

    async def invalidate_report_cache(self, report: str | None = None):
        pattern = f"{REPORT_CACHE_PREFIX}{report}:*" if report else f"{REPORT_CACHE_PREFIX}*"
        try:
            keys = [key async for key in self.client.scan_iter(match=pattern)]
            if keys:
                await self.client.delete(*keys)
        except Exception:
            logger.exception("Redis report cache invalidation failed for %s", report or "all")

    async def invalidate_parking_spaces(self, parking_id: str):
        try:
            keys = [key async for key in self.client.scan_iter(match=f"smartpark:availability:{parking_id}:*")]
            if keys:
                await self.client.delete(*keys)
        except Exception:
            logger.exception("Redis cache invalidation failed for parking %s", parking_id)

    async def acquire_space_lock(self, space_id: str, operation_id: str, ttl_seconds: int) -> bool:
        """Acquire an expiring space lock without overwriting another operation's lock."""
        try:
            return bool(await self.client.set(
                f"smartpark:space-lock:{space_id}", operation_id, ex=ttl_seconds, nx=True
            ))
        except Exception:
            logger.exception("Redis reservation lock failed for space %s", space_id)
            return False

    async def release_space_lock(self, space_id: str, operation_id: str):
        """Release only the lock owned by this operation."""
        try:
            await self.client.eval(
                "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end",
                1, f"smartpark:space-lock:{space_id}", operation_id,
            )
        except Exception:
            logger.exception("Redis reservation lock release failed for space %s", space_id)

    async def close(self):
        await self.client.aclose()

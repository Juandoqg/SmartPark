import json
from datetime import datetime, timedelta, timezone

from app.config.settings import settings
from app.services.reportservice.report_errors import ReportError
from app.services.reportservice.report_service import ReportService

MAX_TIMELINE_BUCKETS = 744


def _as_utc(value):
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _optional_range(start, end):
    start = _as_utc(start) if start is not None else None
    end = _as_utc(end) if end is not None else None
    if start is not None and end is not None and start >= end:
        raise ReportError("La fecha inicial debe ser anterior a la fecha final", 422)
    return start, end


class ReportServiceImpl(ReportService):
    def __init__(self, report_repository, cache=None):
        self.report_repository = report_repository
        self.cache = cache  # RedisCache or None; report results cached per S8

    def _repository(self):
        # Reports are MongoDB aggregations; the PostgreSQL backend does not provide them.
        if self.report_repository is None:
            raise ReportError("Los reportes solo están disponibles con el backend MongoDB", 501)
        return self.report_repository

    async def _run(self, name, params, query):
        """Run a report query through the Redis cache when it is configured (S8)."""
        try:
            if self.cache is None:
                return await query()
            key = f"smartpark:report:{name}:" + json.dumps(
                params, sort_keys=True, separators=(",", ":"), default=lambda value: value.isoformat()
            )
            cached = await self.cache.get_json(key)
            if cached is not None:
                return cached
            payload = json.loads(json.dumps(await query(), default=str))
            await self.cache.set_json(key, payload, ttl_seconds=settings.REDIS_REPORT_TTL_SECONDS)
            return payload
        except ValueError as exc:
            raise ReportError(str(exc), 422) from exc
        except NotImplementedError as exc:
            raise ReportError("Este reporte solo está disponible con el backend MongoDB", 501) from exc

    async def occupancy(self, parking_id=None):
        repository = self._repository()
        return await self._run(
            "occupancy", {"parking_id": parking_id},
            lambda: repository.occupancy_by_parking(parking_id=parking_id),
        )

    async def revenue(self, date_from, date_to, parking_id=None):
        repository = self._repository()
        date_from, date_to = _as_utc(date_from), _as_utc(date_to)
        if date_from >= date_to:
            raise ReportError("La fecha inicial debe ser anterior a la fecha final", 422)
        return await self._run(
            "revenue", {"date_from": date_from, "date_to": date_to, "parking_id": parking_id},
            lambda: repository.revenue_by_parking(date_from, date_to, parking_id=parking_id),
        )

    async def peak_hours(self, start=None, end=None, parking_id=None):
        repository = self._repository()
        start, end = _optional_range(start, end)
        return await self._run(
            "peak_hours", {"start": start, "end": end, "parking_id": parking_id},
            lambda: repository.peak_hours(start, end, parking_id=parking_id),
        )

    async def sessions_summary(self, start=None, end=None, parking_id=None):
        repository = self._repository()
        start, end = _optional_range(start, end)
        return await self._run(
            "sessions", {"start": start, "end": end, "parking_id": parking_id},
            lambda: repository.sessions_summary(start, end, parking_id=parking_id),
        )

    async def reservations_summary(self, start=None, end=None, parking_id=None):
        repository = self._repository()
        start, end = _optional_range(start, end)
        return await self._run(
            "reservations", {"start": start, "end": end, "parking_id": parking_id},
            lambda: repository.reservations_summary(start, end, parking_id=parking_id),
        )

    async def parkings_comparison(self, start=None, end=None):
        repository = self._repository()
        start, end = _optional_range(start, end)
        return await self._run(
            "parkings_comparison", {"start": start, "end": end},
            lambda: repository.parkings_comparison(start, end),
        )

    async def users_behaviour(self, start=None, end=None, parking_id=None, limit=20):
        repository = self._repository()
        start, end = _optional_range(start, end)
        if not 1 <= limit <= 100:
            raise ReportError("El límite debe estar entre 1 y 100", 422)
        return await self._run(
            "users_behaviour", {"start": start, "end": end, "parking_id": parking_id, "limit": limit},
            lambda: repository.users_behaviour(start, end, parking_id=parking_id, limit=limit),
        )

    async def occupancy_timeline(self, start=None, end=None, parking_id=None, bucket="hour"):
        repository = self._repository()
        if bucket not in ("hour", "day"):
            raise ReportError("El intervalo debe ser hour o day", 422)
        end = _as_utc(end) if end is not None else datetime.now(timezone.utc)
        start = _as_utc(start) if start is not None else end - timedelta(hours=24)
        if start >= end:
            raise ReportError("La fecha inicial debe ser anterior a la fecha final", 422)
        size = timedelta(hours=1) if bucket == "hour" else timedelta(days=1)
        first = start.replace(minute=0, second=0, microsecond=0)
        if bucket == "day":
            first = first.replace(hour=0)
        bucket_count = -(-(end - first) // size)  # ceiling: buckets from first until end
        if bucket_count > MAX_TIMELINE_BUCKETS:
            raise ReportError(f"El rango supera {MAX_TIMELINE_BUCKETS} intervalos; reduzca el rango", 422)
        return await self._run(
            "occupancy_timeline", {"start": start, "end": end, "parking_id": parking_id, "bucket": bucket},
            lambda: repository.occupancy_timeline(first, bucket_count, bucket, parking_id=parking_id),
        )

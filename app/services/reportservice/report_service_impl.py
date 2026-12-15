from datetime import timezone

from app.services.reportservice.report_errors import ReportError
from app.services.reportservice.report_service import ReportService

REPORT_CACHE_TTL_SECONDS = 60
SESSION_STATUSES = {"active", "completed"}
SESSION_LIMIT_MAX = 500


def _as_utc(value):
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _optional_range(date_from, date_to):
    date_from = _as_utc(date_from) if date_from is not None else None
    date_to = _as_utc(date_to) if date_to is not None else None
    if date_from is not None and date_to is not None and date_from >= date_to:
        raise ReportError("La fecha inicial debe ser anterior a la fecha final", 422)
    return date_from, date_to


def _iso(value):
    return value.isoformat() if value is not None else None


class ReportServiceImpl(ReportService):
    def __init__(self, report_repository, cache=None, cache_ttl_seconds=REPORT_CACHE_TTL_SECONDS):
        self.report_repository = report_repository
        self.cache = cache
        self.cache_ttl_seconds = cache_ttl_seconds

    def _repository(self):
        # Each backend provides its own report repository implementation.
        if self.report_repository is None:
            raise ReportError("Los reportes no están disponibles con el backend configurado", 501)
        return self.report_repository

    async def _cached(self, report, params, compute):
        """Read a report from Redis when available; compute and cache it otherwise."""
        if self.cache is None:
            return await compute()
        cached = await self.cache.get_report_cache(report, params)
        if cached is not None:
            return cached
        result = await compute()
        await self.cache.set_report_cache(report, params, result, ttl_seconds=self.cache_ttl_seconds)
        return result

    async def occupancy(self, parking_id=None):
        repository = self._repository()
        try:
            return await repository.occupancy_by_parking(parking_id=parking_id)
        except ValueError as exc:
            raise ReportError(str(exc), 422) from exc

    async def peak_hours(self, parking_id=None, date_from=None, date_to=None):
        repository = self._repository()
        date_from, date_to = _optional_range(date_from, date_to)
        params = {"parking_id": parking_id, "date_from": _iso(date_from), "date_to": _iso(date_to)}

        async def compute():
            try:
                return await repository.peak_hours(
                    parking_id=parking_id, date_from=date_from, date_to=date_to
                )
            except ValueError as exc:
                raise ReportError(str(exc), 422) from exc

        return await self._cached("peak-hours", params, compute)

    async def sessions(self, parking_id=None, status=None, date_from=None, date_to=None, limit=100):
        repository = self._repository()
        if status is not None and status not in SESSION_STATUSES:
            raise ReportError("El estado debe ser active o completed", 422)
        if not 1 <= limit <= SESSION_LIMIT_MAX:
            raise ReportError("limit debe estar entre 1 y 500", 422)
        date_from, date_to = _optional_range(date_from, date_to)
        params = {
            "parking_id": parking_id,
            "status": status,
            "date_from": _iso(date_from),
            "date_to": _iso(date_to),
            "limit": limit,
        }

        async def compute():
            try:
                return await repository.sessions(
                    parking_id=parking_id, status=status,
                    date_from=date_from, date_to=date_to, limit=limit,
                )
            except ValueError as exc:
                raise ReportError(str(exc), 422) from exc

        return await self._cached("sessions", params, compute)

    async def reservations(self, parking_id=None, date_from=None, date_to=None):
        repository = self._repository()
        date_from, date_to = _optional_range(date_from, date_to)
        params = {"parking_id": parking_id, "date_from": _iso(date_from), "date_to": _iso(date_to)}

        async def compute():
            try:
                return await repository.reservations(
                    parking_id=parking_id, date_from=date_from, date_to=date_to
                )
            except ValueError as exc:
                raise ReportError(str(exc), 422) from exc

        return await self._cached("reservations", params, compute)

    async def comparison(self, date_from, date_to, parking_id=None):
        repository = self._repository()
        if date_from is None or date_to is None:
            raise ReportError("La fecha inicial y la fecha final son obligatorias", 422)
        date_from, date_to = _optional_range(date_from, date_to)
        params = {"parking_id": parking_id, "date_from": _iso(date_from), "date_to": _iso(date_to)}

        async def compute():
            try:
                return await repository.comparison(date_from, date_to, parking_id=parking_id)
            except ValueError as exc:
                raise ReportError(str(exc), 422) from exc

        return await self._cached("comparison", params, compute)

    async def revenue(self, date_from, date_to, parking_id=None):
        repository = self._repository()
        date_from, date_to = _as_utc(date_from), _as_utc(date_to)
        if date_from >= date_to:
            raise ReportError("La fecha inicial debe ser anterior a la fecha final", 422)
        try:
            return await repository.revenue_by_parking(date_from, date_to, parking_id=parking_id)
        except ValueError as exc:
            raise ReportError(str(exc), 422) from exc

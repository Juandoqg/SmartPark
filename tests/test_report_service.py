from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from app.services.reportservice.report_errors import ReportError
from app.services.reportservice.report_service_impl import ReportServiceImpl

DATE_FROM = datetime(2026, 11, 1, tzinfo=timezone.utc)
DATE_TO = datetime(2026, 12, 1, tzinfo=timezone.utc)


class FakeReportCache:
    def __init__(self):
        self.values = {}
        self.set_calls = []

    async def get_report_cache(self, report, params):
        return self.values.get((report, tuple(sorted(params.items()))))

    async def set_report_cache(self, report, params, value, ttl_seconds):
        self.set_calls.append((report, params, value, ttl_seconds))
        self.values[(report, tuple(sorted(params.items())))] = value
        return True


@pytest.mark.asyncio
async def test_occupancy_delegates_to_repository():
    repository = AsyncMock()
    repository.occupancy_by_parking.return_value = [{"parking_id": "abc", "total_spaces": 10}]
    service = ReportServiceImpl(repository)

    result = await service.occupancy(parking_id="abc")

    assert result == [{"parking_id": "abc", "total_spaces": 10}]
    repository.occupancy_by_parking.assert_awaited_once_with(parking_id="abc")


@pytest.mark.asyncio
async def test_revenue_delegates_range_and_parking_to_repository():
    repository = AsyncMock()
    repository.revenue_by_parking.return_value = [{"parking_id": "abc", "revenue": "15000.00"}]
    service = ReportServiceImpl(repository)

    result = await service.revenue(DATE_FROM, DATE_TO, parking_id="abc")

    assert result == [{"parking_id": "abc", "revenue": "15000.00"}]
    repository.revenue_by_parking.assert_awaited_once_with(DATE_FROM, DATE_TO, parking_id="abc")


@pytest.mark.asyncio
async def test_revenue_treats_naive_dates_as_utc():
    repository = AsyncMock()
    repository.revenue_by_parking.return_value = []
    service = ReportServiceImpl(repository)

    await service.revenue(datetime(2026, 11, 1), datetime(2026, 12, 1))

    assert repository.revenue_by_parking.await_args.args == (DATE_FROM, DATE_TO)


@pytest.mark.asyncio
async def test_revenue_rejects_range_that_does_not_advance():
    repository = AsyncMock()
    service = ReportServiceImpl(repository)

    with pytest.raises(ReportError) as error:
        await service.revenue(DATE_TO, DATE_FROM)

    assert error.value.status_code == 422
    repository.revenue_by_parking.assert_not_awaited()


@pytest.mark.asyncio
async def test_invalid_parking_id_becomes_domain_error():
    repository = AsyncMock()
    repository.occupancy_by_parking.side_effect = ValueError("Identificador inválido")
    repository.revenue_by_parking.side_effect = ValueError("Identificador inválido")
    service = ReportServiceImpl(repository)

    with pytest.raises(ReportError) as occupancy_error:
        await service.occupancy(parking_id="no-es-un-id")
    with pytest.raises(ReportError) as revenue_error:
        await service.revenue(DATE_FROM, DATE_TO, parking_id="no-es-un-id")

    assert occupancy_error.value.status_code == 422
    assert revenue_error.value.status_code == 422


@pytest.mark.asyncio
async def test_reports_are_unavailable_without_a_report_repository():
    service = ReportServiceImpl(None)

    with pytest.raises(ReportError) as occupancy_error:
        await service.occupancy()
    with pytest.raises(ReportError) as revenue_error:
        await service.revenue(DATE_FROM, DATE_TO)

    assert occupancy_error.value.status_code == 501
    assert revenue_error.value.status_code == 501


@pytest.mark.asyncio
async def test_peak_hours_delegates_filters_to_repository():
    repository = AsyncMock()
    repository.peak_hours.return_value = {"total_sessions": 2, "by_hour": [], "by_weekday": []}
    service = ReportServiceImpl(repository)

    result = await service.peak_hours(parking_id="abc", date_from=DATE_FROM, date_to=DATE_TO)

    assert result == {"total_sessions": 2, "by_hour": [], "by_weekday": []}
    repository.peak_hours.assert_awaited_once_with(
        parking_id="abc", date_from=DATE_FROM, date_to=DATE_TO
    )


@pytest.mark.asyncio
async def test_sessions_delegates_filters_and_limit_to_repository():
    repository = AsyncMock()
    repository.sessions.return_value = {"total_sessions": 1, "sessions": []}
    service = ReportServiceImpl(repository)

    result = await service.sessions(
        parking_id="abc", status="completed",
        date_from=DATE_FROM, date_to=DATE_TO, limit=10,
    )

    assert result == {"total_sessions": 1, "sessions": []}
    repository.sessions.assert_awaited_once_with(
        parking_id="abc", status="completed",
        date_from=DATE_FROM, date_to=DATE_TO, limit=10,
    )


@pytest.mark.asyncio
async def test_reservations_treats_naive_dates_as_utc():
    repository = AsyncMock()
    repository.reservations.return_value = {"total_reservations": 0}
    service = ReportServiceImpl(repository)

    await service.reservations(date_from=datetime(2026, 11, 1), date_to=datetime(2026, 12, 1))

    repository.reservations.assert_awaited_once_with(
        parking_id=None, date_from=DATE_FROM, date_to=DATE_TO
    )


@pytest.mark.asyncio
async def test_comparison_delegates_range_and_parking_to_repository():
    repository = AsyncMock()
    repository.comparison.return_value = [{"parking_id": "abc", "occupancy_rate": 50.0}]
    service = ReportServiceImpl(repository)

    result = await service.comparison(DATE_FROM, DATE_TO, parking_id="abc")

    assert result == [{"parking_id": "abc", "occupancy_rate": 50.0}]
    repository.comparison.assert_awaited_once_with(DATE_FROM, DATE_TO, parking_id="abc")


@pytest.mark.asyncio
async def test_new_reports_reject_a_range_that_does_not_advance():
    repository = AsyncMock()
    service = ReportServiceImpl(repository)
    calls = (
        lambda: service.peak_hours(date_from=DATE_TO, date_to=DATE_FROM),
        lambda: service.sessions(date_from=DATE_TO, date_to=DATE_FROM),
        lambda: service.reservations(date_from=DATE_TO, date_to=DATE_FROM),
        lambda: service.comparison(DATE_TO, DATE_FROM),
    )

    for call in calls:
        with pytest.raises(ReportError) as error:
            await call()
        assert error.value.status_code == 422

    repository.peak_hours.assert_not_awaited()
    repository.sessions.assert_not_awaited()
    repository.reservations.assert_not_awaited()
    repository.comparison.assert_not_awaited()


@pytest.mark.asyncio
async def test_sessions_rejects_unknown_status_and_limit():
    repository = AsyncMock()
    service = ReportServiceImpl(repository)

    with pytest.raises(ReportError) as status_error:
        await service.sessions(status="pending")
    with pytest.raises(ReportError) as limit_error:
        await service.sessions(limit=501)

    assert status_error.value.status_code == 422
    assert limit_error.value.status_code == 422
    repository.sessions.assert_not_awaited()


@pytest.mark.asyncio
async def test_new_reports_are_unavailable_without_a_report_repository():
    service = ReportServiceImpl(None)
    calls = (
        lambda: service.peak_hours(),
        lambda: service.sessions(),
        lambda: service.reservations(),
        lambda: service.comparison(DATE_FROM, DATE_TO),
    )

    for call in calls:
        with pytest.raises(ReportError) as error:
            await call()
        assert error.value.status_code == 501


@pytest.mark.asyncio
async def test_new_reports_use_cache_with_ttl_and_filter_aware_keys():
    repository = AsyncMock()
    repository.reservations.return_value = {"total_reservations": 1}
    cache = FakeReportCache()
    service = ReportServiceImpl(repository, cache=cache, cache_ttl_seconds=45)

    first = await service.reservations(parking_id="abc")
    second = await service.reservations(parking_id="abc")

    assert first == second
    assert repository.reservations.await_count == 1
    assert cache.set_calls == [(
        "reservations",
        {"parking_id": "abc", "date_from": None, "date_to": None},
        {"total_reservations": 1},
        45,
    )]

    await service.reservations(parking_id="other")
    assert repository.reservations.await_count == 2


@pytest.mark.asyncio
async def test_cached_empty_report_is_a_cache_hit():
    repository = AsyncMock()
    repository.peak_hours.return_value = {
        "total_sessions": 0, "by_hour": [], "by_weekday": [],
        "peak_hour": None, "peak_weekday": None,
    }
    cache = FakeReportCache()
    service = ReportServiceImpl(repository, cache=cache)

    await service.peak_hours()
    await service.peak_hours()

    assert repository.peak_hours.await_count == 1
    assert cache.set_calls[0][3] == 60


@pytest.mark.asyncio
async def test_report_errors_are_not_cached():
    repository = AsyncMock()
    repository.reservations.side_effect = ValueError("Identificador inválido")
    cache = FakeReportCache()
    service = ReportServiceImpl(repository, cache=cache)

    with pytest.raises(ReportError) as error:
        await service.reservations(parking_id="no-es-un-id")

    assert error.value.status_code == 422
    assert cache.set_calls == []


@pytest.mark.asyncio
async def test_existing_reports_keep_their_behavior_without_cache():
    repository = AsyncMock()
    repository.occupancy_by_parking.return_value = []
    repository.revenue_by_parking.return_value = []
    cache = FakeReportCache()
    service = ReportServiceImpl(repository, cache=cache)

    await service.occupancy()
    await service.occupancy()
    await service.revenue(DATE_FROM, DATE_TO)
    await service.revenue(DATE_FROM, DATE_TO)

    assert repository.occupancy_by_parking.await_count == 2
    assert repository.revenue_by_parking.await_count == 2
    assert cache.set_calls == []

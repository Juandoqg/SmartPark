from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from bson import ObjectId

from app.config.settings import settings
from app.services.reportservice.report_errors import ReportError
from app.services.reportservice.report_service_impl import ReportServiceImpl

DATE_FROM = datetime(2026, 11, 1, tzinfo=timezone.utc)
DATE_TO = datetime(2026, 12, 1, tzinfo=timezone.utc)
FILTERED_REPORTS = ["peak_hours", "sessions_summary", "reservations_summary"]
ALL_NEW_REPORTS = [*FILTERED_REPORTS, "parkings_comparison"]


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
@pytest.mark.parametrize("method", FILTERED_REPORTS)
async def test_filtered_reports_delegate_utc_range_and_parking(method):
    repository = AsyncMock()
    getattr(repository, method).return_value = [{"parking_id": "abc"}]
    service = ReportServiceImpl(repository)

    result = await getattr(service, method)(datetime(2026, 11, 1), DATE_TO, parking_id="abc")

    assert result == [{"parking_id": "abc"}]
    getattr(repository, method).assert_awaited_once_with(DATE_FROM, DATE_TO, parking_id="abc")


@pytest.mark.asyncio
async def test_parkings_comparison_delegates_utc_range_to_repository():
    repository = AsyncMock()
    repository.parkings_comparison.return_value = [{"parking_id": "abc", "revenue": "0"}]
    service = ReportServiceImpl(repository)

    result = await service.parkings_comparison(datetime(2026, 11, 1), DATE_TO)

    assert result == [{"parking_id": "abc", "revenue": "0"}]
    repository.parkings_comparison.assert_awaited_once_with(DATE_FROM, DATE_TO)


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ALL_NEW_REPORTS)
async def test_new_reports_allow_open_ranges(method):
    repository = AsyncMock()
    getattr(repository, method).return_value = []
    service = ReportServiceImpl(repository)

    await getattr(service, method)()

    args = getattr(repository, method).await_args.args
    assert args == (None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ALL_NEW_REPORTS)
async def test_new_reports_reject_range_that_does_not_advance(method):
    repository = AsyncMock()
    service = ReportServiceImpl(repository)

    with pytest.raises(ReportError) as error:
        await getattr(service, method)(DATE_TO, DATE_FROM)

    assert error.value.status_code == 422
    getattr(repository, method).assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("method", FILTERED_REPORTS)
async def test_new_filtered_reports_map_invalid_parking_id_to_domain_error(method):
    repository = AsyncMock()
    getattr(repository, method).side_effect = ValueError("Identificador inválido")
    service = ReportServiceImpl(repository)

    with pytest.raises(ReportError) as error:
        await getattr(service, method)(parking_id="no-es-un-id")

    assert error.value.status_code == 422


@pytest.mark.asyncio
async def test_cache_hit_returns_cached_value_without_querying_repository():
    repository = AsyncMock()
    cache = AsyncMock()
    cache.get_json.return_value = [{"hour": 8, "sessions_count": 3}]
    service = ReportServiceImpl(repository, cache=cache)

    result = await service.peak_hours(DATE_FROM, DATE_TO, parking_id="abc")

    assert result == [{"hour": 8, "sessions_count": 3}]
    repository.peak_hours.assert_not_awaited()
    cache.set_json.assert_not_awaited()


@pytest.mark.asyncio
async def test_cache_miss_computes_and_stores_with_key_and_report_ttl():
    repository = AsyncMock()
    repository.revenue_by_parking.return_value = [{"parking_id": "abc", "revenue": None}]
    cache = AsyncMock()
    cache.get_json.return_value = None
    service = ReportServiceImpl(repository, cache=cache)

    result = await service.revenue(DATE_FROM, DATE_TO, parking_id="abc")

    expected_key = (
        'smartpark:report:revenue:{"date_from":"2026-11-01T00:00:00+00:00",'
        '"date_to":"2026-12-01T00:00:00+00:00","parking_id":"abc"}'
    )
    assert result == [{"parking_id": "abc", "revenue": None}]
    cache.get_json.assert_awaited_once_with(expected_key)
    cache.set_json.assert_awaited_once_with(
        expected_key, [{"parking_id": "abc", "revenue": None}], ttl_seconds=settings.REDIS_REPORT_TTL_SECONDS
    )


@pytest.mark.asyncio
async def test_cache_stores_json_safe_values_for_decimal_results():
    from decimal import Decimal

    repository = AsyncMock()
    repository.parkings_comparison.return_value = [{"parking_id": "abc", "revenue": Decimal("15000.50")}]
    cache = AsyncMock()
    cache.get_json.return_value = None
    service = ReportServiceImpl(repository, cache=cache)

    result = await service.parkings_comparison(DATE_FROM, DATE_TO)

    assert result == [{"parking_id": "abc", "revenue": "15000.50"}]
    assert cache.set_json.await_args.args[1] == [{"parking_id": "abc", "revenue": "15000.50"}]


@pytest.mark.asyncio
async def test_cache_key_is_the_same_for_naive_and_utc_dates():
    cache = AsyncMock()
    cache.get_json.return_value = []
    service = ReportServiceImpl(AsyncMock(), cache=cache)

    await service.sessions_summary(datetime(2026, 11, 1), datetime(2026, 12, 1))
    await service.sessions_summary(DATE_FROM, DATE_TO)

    keys = [call.args[0] for call in cache.get_json.await_args_list]
    assert keys[0] == keys[1]


@pytest.mark.asyncio
async def test_occupancy_is_cached_with_report_ttl():
    repository = AsyncMock()
    repository.occupancy_by_parking.return_value = [{"parking_id": "abc", "total_spaces": 10}]
    cache = AsyncMock()
    cache.get_json.return_value = None
    service = ReportServiceImpl(repository, cache=cache)

    await service.occupancy(parking_id="abc")

    cache.set_json.assert_awaited_once_with(
        'smartpark:report:occupancy:{"parking_id":"abc"}',
        [{"parking_id": "abc", "total_spaces": 10}],
        ttl_seconds=settings.REDIS_REPORT_TTL_SECONDS,
    )


@pytest.mark.asyncio
async def test_report_computes_directly_without_cache():
    repository = AsyncMock()
    repository.peak_hours.return_value = [{"day_of_week": 1, "hour": 8, "sessions_count": 2}]
    service = ReportServiceImpl(repository, cache=None)

    result = await service.peak_hours()

    assert result == [{"day_of_week": 1, "hour": 8, "sessions_count": 2}]


def _stage_names(pipeline):
    return {key for stage in pipeline for key in stage}


def test_peak_hours_pipeline_groups_entries_by_iso_day_and_hour():
    from app.repositories.reports.mongo_report_repository import peak_hours_pipeline

    pipeline = peak_hours_pipeline(DATE_FROM, DATE_TO, parking_id=None)

    assert "$isoDayOfWeek" in str(pipeline)
    assert "$hour" in str(pipeline)
    assert {"$group", "$sort"} <= _stage_names(pipeline)
    assert pipeline[-1] == {"$sort": {"sessions_count": -1, "day_of_week": 1, "hour": 1}}


def test_sessions_summary_pipeline_only_averages_completed_durations():
    from app.repositories.reports.mongo_report_repository import sessions_summary_pipeline

    pipeline = sessions_summary_pipeline(DATE_FROM, DATE_TO, parking_id=None)

    assert {"$group", "$lookup"} <= _stage_names(pipeline)
    assert "$duration_minutes" in str(pipeline)
    assert "completed" in str(pipeline)


def test_reservations_summary_pipeline_counts_every_status():
    from app.repositories.reports.mongo_report_repository import reservations_summary_pipeline

    pipeline = reservations_summary_pipeline(None, None, parking_id=None)

    project = next(stage["$project"] for stage in pipeline if "$project" in stage)
    assert {"pending", "confirmed", "cancelled", "no_show", "completed"} <= set(project)
    assert "expired" not in project
    assert {"$group", "$lookup"} <= _stage_names(pipeline)


def test_reservations_summary_pipeline_counts_legacy_expired_documents_as_no_show():
    from app.repositories.reports.mongo_report_repository import reservations_summary_pipeline

    pipeline = reservations_summary_pipeline(None, None, parking_id=None)

    group = next(stage["$group"] for stage in pipeline if "$group" in stage)
    assert "expired" in str(group["no_show"])


def test_parkings_comparison_pipeline_starts_from_parkings_and_joins_sessions_and_spaces():
    from app.repositories.reports.mongo_report_repository import parkings_comparison_pipeline

    pipeline = parkings_comparison_pipeline(DATE_FROM, DATE_TO)

    lookups = [stage["$lookup"]["from"] for stage in pipeline if "$lookup" in stage]
    assert lookups == ["parking_sessions", "parking_spaces"]
    assert "$project" in _stage_names(pipeline)


def test_parkings_comparison_pipeline_groups_revenue_and_sessions_by_currency():
    from app.repositories.reports.mongo_report_repository import parkings_comparison_pipeline

    pipeline = parkings_comparison_pipeline(DATE_FROM, DATE_TO)

    sessions_lookup = next(stage["$lookup"] for stage in pipeline
                           if "$lookup" in stage and stage["$lookup"]["from"] == "parking_sessions")
    group = next(stage["$group"] for stage in sessions_lookup["pipeline"] if "$group" in stage)
    assert group["_id"] == "$tariff_snapshot.currency"
    project = next(stage["$project"] for stage in pipeline if "$project" in stage)
    assert project["currency"] == {"$ifNull": ["$sessions._id", None]}


@pytest.mark.asyncio
async def test_peak_hours_repository_returns_rows_without_parking_id(monkeypatch):
    from app.repositories.reports import mongo_report_repository as module

    rows = [{"day_of_week": 1, "hour": 17, "sessions_count": 8}]

    class Cursor:
        def __aiter__(self):
            return self._gen()

        async def _gen(self):
            for row in rows:
                yield dict(row)

    collection = AsyncMock()
    collection.aggregate.return_value = Cursor()
    monkeypatch.setattr(module.MongoDB, "get_database", lambda: {"parking_sessions": collection})

    result = await module.MongoReportRepository().peak_hours()

    assert result == rows


@pytest.mark.asyncio
async def test_users_behaviour_delegates_utc_range_parking_and_limit():
    repository = AsyncMock()
    repository.users_behaviour.return_value = [{"user_id": "u1", "sessions_count": 2}]
    service = ReportServiceImpl(repository)

    result = await service.users_behaviour(datetime(2026, 11, 1), DATE_TO, parking_id="abc", limit=5)

    assert result == [{"user_id": "u1", "sessions_count": 2}]
    repository.users_behaviour.assert_awaited_once_with(DATE_FROM, DATE_TO, parking_id="abc", limit=5)


@pytest.mark.asyncio
async def test_users_behaviour_rejects_range_that_does_not_advance():
    repository = AsyncMock()
    service = ReportServiceImpl(repository)

    with pytest.raises(ReportError) as error:
        await service.users_behaviour(DATE_TO, DATE_FROM)

    assert error.value.status_code == 422
    repository.users_behaviour.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [0, 101])
async def test_users_behaviour_rejects_limit_out_of_range(limit):
    repository = AsyncMock()
    service = ReportServiceImpl(repository)

    with pytest.raises(ReportError) as error:
        await service.users_behaviour(limit=limit)

    assert error.value.status_code == 422
    repository.users_behaviour.assert_not_awaited()


@pytest.mark.asyncio
async def test_users_behaviour_cache_hit_skips_repository():
    repository = AsyncMock()
    cache = AsyncMock()
    cache.get_json.return_value = [{"user_id": "u1"}]
    service = ReportServiceImpl(repository, cache=cache)

    result = await service.users_behaviour(DATE_FROM, DATE_TO, parking_id="abc", limit=20)

    assert result == [{"user_id": "u1"}]
    repository.users_behaviour.assert_not_awaited()
    cache.set_json.assert_not_awaited()


@pytest.mark.asyncio
async def test_users_behaviour_cache_miss_stores_with_key_and_report_ttl():
    repository = AsyncMock()
    repository.users_behaviour.return_value = [{"user_id": "u1", "total_spent": "10.00"}]
    cache = AsyncMock()
    cache.get_json.return_value = None
    service = ReportServiceImpl(repository, cache=cache)

    await service.users_behaviour(DATE_FROM, DATE_TO, parking_id="abc", limit=20)

    expected_key = (
        'smartpark:report:users_behaviour:{"end":"2026-12-01T00:00:00+00:00","limit":20,'
        '"parking_id":"abc","start":"2026-11-01T00:00:00+00:00"}'
    )
    cache.get_json.assert_awaited_once_with(expected_key)
    cache.set_json.assert_awaited_once_with(
        expected_key, [{"user_id": "u1", "total_spent": "10.00"}], ttl_seconds=settings.REDIS_REPORT_TTL_SECONDS
    )


def test_users_behaviour_pipeline_groups_spend_by_user_and_currency_and_sorts_by_spend():
    from app.repositories.reports.mongo_report_repository import users_behaviour_pipeline

    pipeline = users_behaviour_pipeline(DATE_FROM, DATE_TO, parking_id="6571f0c2a1b2c3d4e5f60718", limit=5)

    assert pipeline[0]["$match"]["entry_at"] == {"$gte": DATE_FROM, "$lt": DATE_TO}
    assert pipeline[0]["$match"]["parking_id"] is not None
    group = next(stage["$group"] for stage in pipeline if "$group" in stage)
    assert group["_id"] == {"user_id": "$user_id", "currency": "$tariff_snapshot.currency"}
    union = next(stage["$unionWith"] for stage in pipeline if "$unionWith" in stage)
    assert union["coll"] == "reservations"
    assert union["pipeline"][0]["$match"]["starts_at"] == {"$gte": DATE_FROM, "$lt": DATE_TO}
    assert pipeline[-1]["$project"]["currency"] == "$rows.currency"


def test_users_behaviour_pipeline_limits_users_before_unwinding_currency_rows():
    from app.repositories.reports.mongo_report_repository import users_behaviour_pipeline

    pipeline = users_behaviour_pipeline(DATE_FROM, DATE_TO, limit=5)

    limit_index = next(index for index, stage in enumerate(pipeline) if stage == {"$limit": 5})
    unwind_index = next(index for index, stage in enumerate(pipeline) if stage == {"$unwind": "$rows"})
    assert limit_index < unwind_index


def test_users_behaviour_pipeline_keeps_reservation_only_users_with_null_currency_row():
    from app.repositories.reports.mongo_report_repository import users_behaviour_pipeline

    pipeline = users_behaviour_pipeline(DATE_FROM, DATE_TO)

    fallback = next(stage["$addFields"]["rows"]["$cond"][2] for stage in pipeline
                    if "$addFields" in stage and "rows" in stage["$addFields"]
                    and "$cond" in stage["$addFields"]["rows"])
    assert fallback == [{"currency": None, "sessions_count": 0, "total_spent": 0, "avg_duration_minutes": None}]


@pytest.mark.asyncio
async def test_users_behaviour_repository_serializes_ids_and_decimal_spend(monkeypatch):
    from decimal import Decimal

    from bson import ObjectId
    from bson.decimal128 import Decimal128

    from app.repositories.reports import mongo_report_repository as module

    user_id = ObjectId()
    rows = [{"user_id": user_id, "user_name": "Ana Pérez", "sessions_count": 2,
             "total_spent": Decimal128("15000.50"), "avg_duration_minutes": 45.0, "reservations_count": 0,
             "cancelled_reservations": 0, "cancellation_rate": 0}]

    class Cursor:
        def __aiter__(self):
            return self._gen()

        async def _gen(self):
            for row in rows:
                yield dict(row)

    collection = AsyncMock()
    collection.aggregate.return_value = Cursor()
    monkeypatch.setattr(module.MongoDB, "get_database", lambda: {"parking_sessions": collection})

    result = await module.MongoReportRepository().users_behaviour()

    assert result[0]["user_id"] == str(user_id)
    assert result[0]["total_spent"] == Decimal("15000.50")


def _fake_cursor(rows):
    class Cursor:
        def __aiter__(self):
            return self._gen()

        async def _gen(self):
            for row in rows:
                yield dict(row)

    return Cursor()


@pytest.mark.asyncio
async def test_parkings_comparison_repository_keeps_currencies_in_separate_rows(monkeypatch):
    from decimal import Decimal

    from bson import ObjectId
    from bson.decimal128 import Decimal128

    from app.repositories.reports import mongo_report_repository as module

    parking_id = ObjectId()
    rows = [
        {"parking_id": parking_id, "parking_name": "Sede Norte", "city": "Bogota", "currency": "COP",
         "revenue": Decimal128("7000"), "sessions_count": 2, "occupancy_rate": 33.33},
        {"parking_id": parking_id, "parking_name": "Sede Norte", "city": "Bogota", "currency": "USD",
         "revenue": Decimal128("10"), "sessions_count": 1, "occupancy_rate": 33.33},
    ]
    collection = AsyncMock()
    collection.aggregate.return_value = _fake_cursor(rows)
    monkeypatch.setattr(module.MongoDB, "get_database", lambda: {"parkings": collection})

    result = await module.MongoReportRepository().parkings_comparison()

    assert [(row["currency"], row["revenue"]) for row in result] == [
        ("COP", Decimal("7000")), ("USD", Decimal("10"))]
    assert all(row["parking_id"] == str(parking_id) for row in result)


@pytest.mark.asyncio
async def test_users_behaviour_repository_keeps_currencies_in_separate_rows(monkeypatch):
    from decimal import Decimal

    from bson import ObjectId
    from bson.decimal128 import Decimal128

    from app.repositories.reports import mongo_report_repository as module

    user_id = ObjectId()
    rows = [
        {"user_id": user_id, "user_name": "Ana", "currency": "COP", "sessions_count": 2,
         "total_spent": Decimal128("7000"), "avg_duration_minutes": 31.0, "reservations_count": 1,
         "cancelled_reservations": 0, "cancellation_rate": 0},
        {"user_id": user_id, "user_name": "Ana", "currency": "USD", "sessions_count": 1,
         "total_spent": Decimal128("10"), "avg_duration_minutes": 61.0, "reservations_count": 1,
         "cancelled_reservations": 0, "cancellation_rate": 0},
    ]
    collection = AsyncMock()
    collection.aggregate.return_value = _fake_cursor(rows)
    monkeypatch.setattr(module.MongoDB, "get_database", lambda: {"parking_sessions": collection})

    result = await module.MongoReportRepository().users_behaviour()

    assert [(row["currency"], row["total_spent"]) for row in result] == [
        ("COP", Decimal("7000")), ("USD", Decimal("10"))]
    assert result[0]["cancellation_rate"] == 0


TIMELINE_PARKING_ID = "6571f0c2a1b2c3d4e5f60718"


@pytest.mark.asyncio
async def test_occupancy_timeline_defaults_to_last_24_hours_by_hour():
    repository = AsyncMock()
    repository.occupancy_timeline.return_value = []
    service = ReportServiceImpl(repository)

    before = datetime.now(timezone.utc)
    await service.occupancy_timeline()
    after = datetime.now(timezone.utc)

    first, count, bucket = repository.occupancy_timeline.await_args.args
    assert bucket == "hour"
    assert before - timedelta(hours=25) < first <= after - timedelta(hours=24)
    assert count in (24, 25)
    assert repository.occupancy_timeline.await_args.kwargs == {"parking_id": None}


@pytest.mark.asyncio
async def test_occupancy_timeline_floors_start_to_bucket_and_counts_buckets_to_end():
    repository = AsyncMock()
    repository.occupancy_timeline.return_value = []
    service = ReportServiceImpl(repository)

    await service.occupancy_timeline(datetime(2026, 11, 1, 8, 30), datetime(2026, 11, 1, 11, 10),
                                     parking_id="abc", bucket="hour")

    assert repository.occupancy_timeline.await_args.args == (datetime(2026, 11, 1, 8, tzinfo=timezone.utc), 4, "hour")
    assert repository.occupancy_timeline.await_args.kwargs == {"parking_id": "abc"}


@pytest.mark.asyncio
async def test_occupancy_timeline_day_bucket_floors_to_midnight():
    repository = AsyncMock()
    repository.occupancy_timeline.return_value = []
    service = ReportServiceImpl(repository)

    await service.occupancy_timeline(datetime(2026, 11, 1, 8), datetime(2026, 11, 3, 1), bucket="day")

    assert repository.occupancy_timeline.await_args.args == (datetime(2026, 11, 1, tzinfo=timezone.utc), 3, "day")


@pytest.mark.asyncio
async def test_occupancy_timeline_rejects_unknown_bucket():
    repository = AsyncMock()
    service = ReportServiceImpl(repository)

    with pytest.raises(ReportError) as error:
        await service.occupancy_timeline(DATE_FROM, DATE_TO, bucket="week")

    assert error.value.status_code == 422
    repository.occupancy_timeline.assert_not_awaited()


@pytest.mark.asyncio
async def test_occupancy_timeline_rejects_more_than_744_buckets():
    repository = AsyncMock()
    service = ReportServiceImpl(repository)

    with pytest.raises(ReportError) as error:
        await service.occupancy_timeline(DATE_FROM, DATE_FROM + timedelta(hours=745), bucket="hour")
    with pytest.raises(ReportError) as day_error:
        await service.occupancy_timeline(DATE_FROM, DATE_FROM + timedelta(days=745), bucket="day")

    assert error.value.status_code == 422
    assert day_error.value.status_code == 422
    repository.occupancy_timeline.assert_not_awaited()


@pytest.mark.asyncio
async def test_occupancy_timeline_accepts_exactly_744_buckets():
    repository = AsyncMock()
    repository.occupancy_timeline.return_value = []
    service = ReportServiceImpl(repository)

    await service.occupancy_timeline(DATE_FROM, DATE_FROM + timedelta(hours=744), bucket="hour")

    assert repository.occupancy_timeline.await_args.args[1] == 744


@pytest.mark.asyncio
async def test_occupancy_timeline_rejects_start_not_before_end():
    repository = AsyncMock()
    service = ReportServiceImpl(repository)

    with pytest.raises(ReportError) as error:
        await service.occupancy_timeline(DATE_TO, DATE_FROM)

    assert error.value.status_code == 422
    repository.occupancy_timeline.assert_not_awaited()


@pytest.mark.asyncio
async def test_occupancy_timeline_cache_hit_skips_repository():
    repository = AsyncMock()
    cache = AsyncMock()
    cache.get_json.return_value = [{"bucket_start": "2026-11-01T08:00:00+00:00", "active_sessions": 2}]
    service = ReportServiceImpl(repository, cache=cache)

    result = await service.occupancy_timeline(DATE_FROM, DATE_FROM + timedelta(hours=3), parking_id="abc")

    assert result == [{"bucket_start": "2026-11-01T08:00:00+00:00", "active_sessions": 2}]
    repository.occupancy_timeline.assert_not_awaited()
    cache.set_json.assert_not_awaited()


@pytest.mark.asyncio
async def test_occupancy_timeline_cache_miss_stores_with_key_and_report_ttl():
    repository = AsyncMock()
    repository.occupancy_timeline.return_value = [{"bucket_start": DATE_FROM, "active_sessions": 1}]
    cache = AsyncMock()
    cache.get_json.return_value = None
    service = ReportServiceImpl(repository, cache=cache)

    await service.occupancy_timeline(DATE_FROM, DATE_FROM + timedelta(hours=2), parking_id="abc", bucket="hour")

    expected_key = (
        'smartpark:report:occupancy_timeline:{"bucket":"hour","end":"2026-11-01T02:00:00+00:00",'
        '"parking_id":"abc","start":"2026-11-01T00:00:00+00:00"}'
    )
    cache.get_json.assert_awaited_once_with(expected_key)
    cache.set_json.assert_awaited_once_with(
        expected_key,
        [{"bucket_start": "2026-11-01 00:00:00+00:00", "active_sessions": 1}],
        ttl_seconds=settings.REDIS_REPORT_TTL_SECONDS,
    )


def test_occupancy_timeline_pipeline_generates_buckets_joins_spaces_and_sessions():
    from app.repositories.reports.mongo_report_repository import occupancy_timeline_pipeline

    pipeline = occupancy_timeline_pipeline(DATE_FROM, 24, "hour", parking_id=TIMELINE_PARKING_ID)

    assert pipeline[0] == {"$match": {"_id": ObjectId(TIMELINE_PARKING_ID)}}
    lookups = [stage["$lookup"]["from"] for stage in pipeline if "$lookup" in stage]
    assert lookups == ["parking_spaces", "parking_sessions"]
    text = str(pipeline)
    assert "$range" in text
    assert "out_of_service" in text
    assert "$$bucket_end" in text
    assert "$group" in _stage_names(pipeline)
    assert pipeline[-1] == {"$sort": {"bucket_start": 1}}


def test_occupancy_timeline_pipeline_without_parking_has_no_parking_filter():
    from app.repositories.reports.mongo_report_repository import occupancy_timeline_pipeline

    pipeline = occupancy_timeline_pipeline(DATE_FROM, 24, "day")

    assert not any("$match" in stage and "_id" in stage["$match"] for stage in pipeline)


@pytest.mark.asyncio
async def test_occupancy_timeline_repository_serializes_buckets_as_utc(monkeypatch):
    from app.repositories.reports import mongo_report_repository as module

    rows = [{"bucket_start": datetime(2026, 11, 1, 8), "active_sessions": 3, "occupancy_rate": 75.0}]

    class Cursor:
        def __aiter__(self):
            return self._gen()

        async def _gen(self):
            for row in rows:
                yield dict(row)

    collection = AsyncMock()
    collection.aggregate.return_value = Cursor()
    monkeypatch.setattr(module.MongoDB, "get_database", lambda: {"parkings": collection})

    result = await module.MongoReportRepository().occupancy_timeline(datetime(2026, 11, 1, 8), 1, "hour")

    assert result == [{"bucket_start": datetime(2026, 11, 1, 8, tzinfo=timezone.utc),
                       "active_sessions": 3, "occupancy_rate": 75.0}]


@pytest.mark.asyncio
async def test_postgres_report_repository_serves_sql_reports_and_501_for_mongo_only_ones():
    from app.repositories.reports.postgres_report_repository import PostgresReportRepository

    service = ReportServiceImpl(PostgresReportRepository())  # must be instantiable (Postgres backend startup)

    with pytest.raises(ReportError) as error:
        await service.peak_hours()
    assert error.value.status_code == 501

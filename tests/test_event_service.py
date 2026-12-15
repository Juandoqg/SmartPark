from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from app.services.eventservice.event_errors import EventError
from app.services.eventservice.event_service_impl import EventServiceImpl

START = datetime(2026, 12, 14, 8, 0, tzinfo=timezone.utc)
END = datetime(2026, 12, 14, 18, 0, tzinfo=timezone.utc)


def make_service():
    repository = AsyncMock()
    repository.find.return_value = [{"id": "e1", "type": "session.entry"}]
    return EventServiceImpl(repository), repository


@pytest.mark.asyncio
async def test_list_without_repository_is_not_implemented():
    service = EventServiceImpl(None)

    with pytest.raises(EventError) as error:
        await service.list()

    assert error.value.status_code == 501


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [0, 501])
async def test_list_rejects_limit_outside_1_to_500(limit):
    service, repository = make_service()

    with pytest.raises(EventError) as error:
        await service.list(limit=limit)

    assert error.value.status_code == 422
    repository.find.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_rejects_start_not_before_end():
    service, repository = make_service()

    with pytest.raises(EventError) as error:
        await service.list(start=END, end=START)

    assert error.value.status_code == 422
    repository.find.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_delegates_filters_and_limit_to_repository():
    service, repository = make_service()

    result = await service.list(parking_id="p1", type="session.entry", start=START, end=END, limit=500)

    assert result == [{"id": "e1", "type": "session.entry"}]
    repository.find.assert_awaited_once_with(
        parking_id="p1", type="session.entry", start=START, end=END, limit=500,
    )


@pytest.mark.asyncio
async def test_list_defaults_to_no_filters_and_limit_100():
    service, repository = make_service()

    await service.list()

    repository.find.assert_awaited_once_with(parking_id=None, type=None, start=None, end=None, limit=100)

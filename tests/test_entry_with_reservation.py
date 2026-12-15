from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.database.redis_cache import ALERT_RESERVATIONS_ZSET
from app.services.parkingsessionservice.parking_session_errors import ParkingSessionError
from app.services.parkingsessionservice.parking_session_service_impl import ParkingSessionServiceImpl

OWNER = {"id": "u1", "role": "user"}
OTHER = {"id": "u2", "role": "user"}
HOLDING = {"id": "r1", "parking_id": "p1", "space_id": "s1", "user_id": "u1", "status": "confirmed"}


def make_service(space_status="reserved", holding=HOLDING, event_repository=None, cache=None, vehicle_owner="u1"):
    spaces = AsyncMock()
    spaces.sync_reserved.return_value = []
    spaces.find_by_id.return_value = {"parking_id": "p1", "allowed_vehicle_types": ["car"], "status": space_status}
    vehicles = AsyncMock()
    vehicles.find_by_id.return_value = {"user_id": vehicle_owner, "vehicle_type": "car"}
    tariffs = AsyncMock()
    tariffs.find_by_id.return_value = {
        "parking_id": "p1", "vehicle_type": "car", "active": True, "name": "std", "currency": "COP",
        "hourly_rate": "1000", "reservation_rate": "800", "billing_increment_minutes": 60,
    }
    sessions = AsyncMock()
    sessions.find_by_idempotency_key.return_value = None
    sessions.find_active_by_vehicle.return_value = None
    sessions.create_active.return_value = {"id": "ses1", "parking_id": "p1", "entry_at": datetime.now(timezone.utc)}
    reservations = AsyncMock()
    reservations.find_entry_reservation.return_value = holding
    reservations.mark_completed.return_value = {**(holding or {}), "status": "completed"}
    service = ParkingSessionServiceImpl(spaces, vehicles, tariffs, sessions, cache=cache,
                                        event_repository=event_repository, reservation_repository=reservations)
    return service, sessions, reservations


def entry(reservation_id=None):
    values = {"parking_id": "p1", "space_id": "s1", "vehicle_id": "v1", "tariff_id": "t1",
              "idempotency_key": "key-12345", "reservation_id": reservation_id}
    return SimpleNamespace(model_dump=lambda: dict(values), **values)


def test_session_service_does_not_import_pymongo():
    import inspect

    from app.services.parkingsessionservice import parking_session_service_impl

    assert "pymongo" not in inspect.getsource(parking_session_service_impl)


@pytest.mark.asyncio
async def test_owner_with_reservation_enters_reserved_space_and_completes_reservation():
    cache = AsyncMock()
    cache.acquire_space_lock.return_value = True
    events = AsyncMock()
    service, sessions, reservations = make_service(event_repository=events, cache=cache)

    session = await service.entry(entry(), OWNER)

    assert session["id"] == "ses1"
    sessions.create_active.assert_awaited_once()
    reservations.find_entry_reservation.assert_awaited_once()
    assert reservations.find_entry_reservation.await_args.kwargs["user_id"] == "u1"
    reservations.mark_completed.assert_awaited_once_with("r1", "ses1")
    cache.untrack.assert_any_await(ALERT_RESERVATIONS_ZSET, "r1")
    recorded = events.record.await_args.args[0]
    assert recorded["type"] == "reservation.completed"
    assert recorded["entity_id"] == "r1"
    assert recorded["user_id"] == "u1"


@pytest.mark.asyncio
async def test_entry_with_reservation_id_looks_up_that_reservation():
    service, _, reservations = make_service()

    await service.entry(entry(reservation_id="r1"), OWNER)

    assert reservations.find_entry_reservation.await_args.kwargs["reservation_id"] == "r1"


@pytest.mark.asyncio
async def test_entry_without_reservation_id_auto_finds_reservation_by_user_and_space():
    service, _, reservations = make_service()

    await service.entry(entry(), OWNER)

    kwargs = reservations.find_entry_reservation.await_args.kwargs
    assert kwargs["reservation_id"] is None
    assert kwargs["user_id"] == "u1"
    assert reservations.find_entry_reservation.await_args.args[0] == "s1"


@pytest.mark.asyncio
async def test_other_user_cannot_enter_a_space_reserved_for_someone_else_409():
    # OTHER owns the vehicle but has no hold on this space; the holder r1 belongs to someone else.
    service, sessions, reservations = make_service(holding=None, vehicle_owner="u2")

    with pytest.raises(ParkingSessionError) as exc:
        await service.entry(entry(reservation_id="r1"), OTHER)

    assert exc.value.status_code == 409
    sessions.create_active.assert_not_awaited()
    reservations.mark_completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_entry_into_reserved_space_without_reservation_is_409():
    service, sessions, reservations = make_service(holding=None)

    with pytest.raises(ParkingSessionError) as exc:
        await service.entry(entry(), OWNER)

    assert exc.value.status_code == 409
    sessions.create_active.assert_not_awaited()
    reservations.mark_completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_reservation_outside_hold_window_is_409():
    service, sessions, reservations = make_service(holding=None)

    with pytest.raises(ParkingSessionError) as exc:
        await service.entry(entry(reservation_id="r1"), OWNER)

    assert exc.value.status_code == 409
    kwargs = reservations.find_entry_reservation.await_args.kwargs
    # The window is checked against now with the hold and grace settings, not a fixed time.
    assert isinstance(kwargs["now"], datetime)
    assert kwargs["hold_minutes"] == 15
    assert kwargs["grace_minutes"] == 15
    sessions.create_active.assert_not_awaited()


@pytest.mark.asyncio
async def test_available_space_entry_does_not_need_a_reservation():
    service, sessions, reservations = make_service(space_status="available", holding=None)

    session = await service.entry(entry(), OWNER)

    assert session["id"] == "ses1"
    reservations.find_entry_reservation.assert_not_awaited()
    reservations.mark_completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_occupied_space_still_rejected_even_with_reservation():
    service, sessions, reservations = make_service(space_status="occupied")

    with pytest.raises(ParkingSessionError) as exc:
        await service.entry(entry(reservation_id="r1"), OWNER)

    assert exc.value.status_code == 409
    sessions.create_active.assert_not_awaited()

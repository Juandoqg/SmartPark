from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.config.settings import settings
from app.services.parkingsessionservice.parking_session_service_impl import ParkingSessionServiceImpl
from app.services.parkingspaceservice.parking_space_service_impl import ParkingSpaceServiceImpl
from app.services.reservationservice.reservation_service_impl import ReservationServiceImpl

USER = {"id": "u1", "role": "user"}
STARTS_AT = datetime.now(timezone.utc) + timedelta(hours=2)
ENDS_AT = STARTS_AT + timedelta(hours=1)


def space_repository(order=None, affected=()):
    spaces = AsyncMock()
    spaces.sync_reserved.return_value = list(affected)
    spaces.find_by_parking.return_value = []
    if order is not None:
        spaces.sync_reserved.side_effect = lambda *a, **k: order.append("sync") or list(affected)
        spaces.find_by_parking.side_effect = lambda *a, **k: order.append("list") or []
    return spaces


def parking_space_service(order=None, affected=(), cache=None):
    parkings = AsyncMock()
    parkings.find_by_id.return_value = {"id": "p1", "zones": []}
    spaces = space_repository(order, affected)
    return ParkingSpaceServiceImpl(parkings, spaces, cache=cache), spaces


def assert_sync_args(spaces, parking_id):
    spaces.sync_reserved.assert_awaited_once()
    args = spaces.sync_reserved.await_args.args
    assert args[0] == parking_id
    assert isinstance(args[1], datetime)
    assert args[2] == settings.RESERVATION_HOLD_MINUTES_BEFORE
    assert args[3] == settings.RESERVATION_CONFIRM_GRACE_MINUTES


def test_hold_minutes_before_setting_defaults_to_15():
    assert settings.RESERVATION_HOLD_MINUTES_BEFORE == 15


@pytest.mark.asyncio
async def test_availability_syncs_reserved_spaces_before_reading_available_spaces():
    order = []
    service, spaces = parking_space_service(order)

    await service.availability("p1")

    assert order == ["sync", "list"]
    assert_sync_args(spaces, "p1")


@pytest.mark.asyncio
async def test_space_listing_syncs_reserved_spaces_before_listing():
    order = []
    service, spaces = parking_space_service(order)

    await service.find_by_parking("p1")

    assert order == ["sync", "list"]
    assert_sync_args(spaces, "p1")


@pytest.mark.asyncio
async def test_sync_invalidates_availability_cache_for_each_changed_parking():
    cache = AsyncMock()
    service, _ = parking_space_service(affected=["p1", "p2"], cache=cache)

    await service.availability("p1")

    assert sorted(call.args[0] for call in cache.invalidate_parking_spaces.await_args_list) == ["p1", "p2"]


@pytest.mark.asyncio
async def test_sync_without_changes_keeps_availability_cache():
    cache = AsyncMock()
    cache.get_json.return_value = None
    service, _ = parking_space_service(affected=[], cache=cache)

    await service.availability("p1")

    cache.invalidate_parking_spaces.assert_not_awaited()


def session_service(space_status="available", affected=()):
    spaces = space_repository(affected=affected)
    spaces.find_by_id.return_value = {"parking_id": "p1", "allowed_vehicle_types": ["car"], "status": space_status}
    vehicles = AsyncMock()
    vehicles.find_by_id.return_value = {"user_id": "u1", "vehicle_type": "car"}
    tariffs = AsyncMock()
    tariffs.find_by_id.return_value = {
        "parking_id": "p1", "vehicle_type": "car", "active": True, "name": "std", "currency": "COP",
        "hourly_rate": "1000", "reservation_rate": "800", "billing_increment_minutes": 60,
    }
    sessions = AsyncMock()
    sessions.find_by_idempotency_key.return_value = None
    sessions.find_active_by_vehicle.return_value = None
    sessions.create_active.return_value = {"id": "ses1", "parking_id": "p1", "entry_at": datetime.now(timezone.utc)}
    return ParkingSessionServiceImpl(spaces, vehicles, tariffs, sessions), spaces


ENTRY = SimpleNamespace(
    parking_id="p1", space_id="s1", vehicle_id="v1", tariff_id="t1", idempotency_key="key-12345",
    model_dump=lambda: {"parking_id": "p1", "space_id": "s1", "vehicle_id": "v1", "tariff_id": "t1",
                        "idempotency_key": "key-12345"},
)


@pytest.mark.asyncio
async def test_entry_syncs_reserved_spaces_before_reading_the_space():
    service, spaces = session_service()
    order = []
    spaces.sync_reserved.side_effect = lambda *a, **k: order.append("sync") or []
    spaces.find_by_id.side_effect = lambda *a, **k: order.append("read") or {
        "parking_id": "p1", "allowed_vehicle_types": ["car"], "status": "available"}

    await service.entry(ENTRY, USER)

    assert order[:2] == ["sync", "read"]
    assert_sync_args(spaces, "p1")


@pytest.mark.asyncio
async def test_entry_invalidates_cache_when_sync_changes_spaces():
    cache = AsyncMock()
    cache.acquire_space_lock.return_value = True
    service, spaces = session_service(affected=["p1"])
    service.cache = cache

    await service.entry(ENTRY, USER)

    cache.invalidate_parking_spaces.assert_any_await("p1")


def reservation_service(affected=()):
    spaces = space_repository(affected=affected)
    spaces.find_by_id.return_value = {"parking_id": "p1", "status": "available", "allowed_vehicle_types": ["carro"]}
    vehicles = AsyncMock()
    vehicles.find_by_id.return_value = {"user_id": "u1", "vehicle_type": "carro"}
    tariffs = AsyncMock()
    tariffs.find_by_id.return_value = {
        "parking_id": "p1", "vehicle_type": "carro", "active": True, "name": "Base", "currency": "COP",
        "hourly_rate": 1000, "reservation_rate": 0, "billing_increment_minutes": 60,
    }
    reservations = AsyncMock()
    reservations.find_by_idempotency_key.return_value = None
    reservations.has_overlap.return_value = False
    reservations.resolve_no_shows.return_value = []
    reservations.create.side_effect = lambda data: {"id": "r1", **data}
    reservations.confirm.return_value = {"id": "r1", "parking_id": "p1", "status": "confirmed"}
    reservations.cancel.return_value = {"id": "r1", "parking_id": "p1", "status": "cancelled"}
    return ReservationServiceImpl(spaces, vehicles, tariffs, reservations), spaces, reservations


def create_data():
    values = {"space_id": "s1", "vehicle_id": "v1", "tariff_id": "t1", "starts_at": STARTS_AT, "ends_at": ENDS_AT,
              "idempotency_key": "idem-12345678"}
    return SimpleNamespace(model_dump=lambda: dict(values), **values)


@pytest.mark.asyncio
async def test_reservation_create_syncs_parking_after_creating_the_reservation():
    service, spaces, reservations = reservation_service()
    order = []
    reservations.create.side_effect = lambda data: order.append("create") or {"id": "r1", **data}
    spaces.sync_reserved.side_effect = lambda *a, **k: order.append("sync") or []

    await service.create(create_data(), USER)

    assert order == ["create", "sync"]
    assert spaces.sync_reserved.await_args.args[0] == "p1"


@pytest.mark.asyncio
async def test_reservation_confirm_cancel_and_no_show_sync_affected_parkings():
    service, spaces, reservations = reservation_service()
    reservations.resolve_no_shows.return_value = [{"id": "r9", "parking_id": "p7", "user_id": "u9"}]

    await service.confirm("r1", USER)
    assert spaces.sync_reserved.await_args.args[0] == "p1"

    await service.cancel("r1", USER, "Cambio de planes")
    assert spaces.sync_reserved.await_args.args[0] == "p1"

    await service.resolve_no_shows()
    assert spaces.sync_reserved.await_args.args[0] == "p7"


@pytest.mark.asyncio
async def test_reservation_no_show_without_resolved_rows_does_not_sync():
    service, spaces, reservations = reservation_service()
    reservations.resolve_no_shows.return_value = []

    await service.resolve_no_shows()

    spaces.sync_reserved.assert_not_awaited()


@pytest.mark.asyncio
async def test_exit_syncs_reserved_spaces_after_closing_session():
    cache = AsyncMock()
    spaces = space_repository(affected=["p1"])
    vehicles = AsyncMock()
    tariffs = AsyncMock()
    sessions = AsyncMock()
    sessions.find_by_id.return_value = {
        "id": "ses1", "status": "active", "user_id": "u1", "parking_id": "p1",
        "entry_at": datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc),
        "tariff_snapshot": {"hourly_rate": "1000", "billing_increment_minutes": 60},
    }
    sessions.close_active.return_value = {"id": "ses1", "status": "completed", "parking_id": "p1"}
    service = ParkingSessionServiceImpl(spaces, vehicles, tariffs, sessions, cache=cache)

    await service.exit("ses1", USER)

    assert_sync_args(spaces, "p1")
    assert cache.invalidate_parking_spaces.await_count == 2

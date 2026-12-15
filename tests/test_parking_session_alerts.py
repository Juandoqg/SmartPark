from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.database.redis_cache import ALERT_SESSIONS_ZSET
from app.services.parkingsessionservice.parking_session_service_impl import ParkingSessionServiceImpl

USER = {"id": "u1", "role": "user"}
ENTRY = {
    "parking_id": "p1", "space_id": "s1", "vehicle_id": "v1", "tariff_id": "t1",
    "idempotency_key": "key-12345",
}


def make_service(cache=None):
    spaces = AsyncMock()
    spaces.find_by_id.return_value = {"parking_id": "p1", "allowed_vehicle_types": ["car"], "status": "available"}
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
    sessions.find_by_id.return_value = {
        "id": "ses1", "status": "active", "user_id": "u1", "parking_id": "p1",
        "entry_at": datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc),
        "tariff_snapshot": {"hourly_rate": "1000", "billing_increment_minutes": 60},
    }
    sessions.close_active.return_value = {"id": "ses1", "status": "completed"}
    return ParkingSessionServiceImpl(spaces, vehicles, tariffs, sessions, cache=cache), sessions


def make_cache():
    cache = AsyncMock()
    cache.acquire_space_lock.return_value = True
    return cache


@pytest.mark.asyncio
async def test_entry_tracks_session_deadline_in_alert_zset():
    cache = make_cache()
    service, _ = make_service(cache)

    session = await service.entry(SimpleNamespace(model_dump=lambda: dict(ENTRY), **ENTRY), USER)

    cache.track_deadline.assert_awaited_once()
    zset, member, score = cache.track_deadline.await_args.args
    assert (zset, member) == (ALERT_SESSIONS_ZSET, "ses1")
    assert score == session["entry_at"].timestamp()


@pytest.mark.asyncio
async def test_exit_untracks_session_from_alert_zset():
    cache = make_cache()
    service, _ = make_service(cache)

    await service.exit("ses1", USER)

    cache.untrack.assert_awaited_once_with(ALERT_SESSIONS_ZSET, "ses1")


@pytest.mark.asyncio
async def test_entry_and_exit_work_without_cache():
    service, _ = make_service(cache=None)

    session = await service.entry(SimpleNamespace(model_dump=lambda: dict(ENTRY), **ENTRY), USER)
    completed = await service.exit("ses1", USER)

    assert session["id"] == "ses1"
    assert completed["status"] == "completed"


@pytest.mark.asyncio
async def test_list_sessions_maps_invalid_parking_id_to_422():
    from app.services.parkingsessionservice.parking_session_errors import ParkingSessionError

    service, sessions = make_service(cache=None)
    sessions.find.side_effect = ValueError("Identificador inválido")

    with pytest.raises(ParkingSessionError) as error:
        await service.list_sessions(USER, parking_id="invalido")

    assert error.value.status_code == 422


def test_list_sessions_route_returns_422_on_invalid_parking_id():
    from fastapi.testclient import TestClient

    from app.auth import get_current_user
    from app.dependencies import get_parking_session_service
    from app.main import app

    service, sessions = make_service(cache=None)
    sessions.find.side_effect = ValueError("Identificador inválido")
    app.dependency_overrides[get_current_user] = lambda: USER
    app.dependency_overrides[get_parking_session_service] = lambda: service
    try:
        response = TestClient(app).get("/api/v1/sessions?parking_id=no-es-un-id")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert response.json()["detail"] == "Identificador inválido"

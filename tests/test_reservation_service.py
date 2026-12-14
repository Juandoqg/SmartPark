from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.config.settings import settings
from app.database.redis_cache import ALERT_RESERVATIONS_ZSET
from app.services.reservationservice.reservation_errors import ReservationError
from app.services.reservationservice.reservation_service_impl import ReservationServiceImpl

USER = {"id": "u1"}
STARTS_AT = datetime.now(timezone.utc) + timedelta(hours=2)
ENDS_AT = STARTS_AT + timedelta(hours=1)
GRACE = timedelta(minutes=settings.RESERVATION_CONFIRM_GRACE_MINUTES)


class FakeCache:
    def __init__(self):
        self.tracked = {}
        self.untracked = []

    async def acquire_space_lock(self, space_id, operation_id, ttl_seconds):
        return True

    async def release_space_lock(self, space_id, operation_id):
        return None

    async def track_deadline(self, zset, member, score):
        self.tracked[(zset, member)] = score

    async def untrack(self, zset, member):
        self.untracked.append((zset, member))


def make_repositories(order=None):
    space_repository = AsyncMock()
    space_repository.find_by_id.return_value = {
        "parking_id": "p1", "status": "available", "allowed_vehicle_types": ["carro"],
    }
    vehicle_repository = AsyncMock()
    vehicle_repository.find_by_id.return_value = {"user_id": "u1", "vehicle_type": "carro"}
    tariff_repository = AsyncMock()
    tariff_repository.find_by_id.return_value = {
        "parking_id": "p1", "vehicle_type": "carro", "active": True, "name": "Base", "currency": "COP",
        "hourly_rate": 1000, "reservation_rate": 0, "billing_increment_minutes": 60,
    }
    reservation_repository = AsyncMock()
    reservation_repository.find_by_idempotency_key.return_value = None
    reservation_repository.has_overlap.return_value = False
    reservation_repository.expire_overdue.return_value = []
    reservation_repository.create.side_effect = lambda data: {"id": "r1", **data}
    if order is not None:
        reservation_repository.expire_overdue.side_effect = lambda *a, **k: order.append("expire") or []
        reservation_repository.find_by_idempotency_key.side_effect = lambda *a: order.append("create") or None
        reservation_repository.find_by_user.side_effect = lambda *a: order.append("list") or []
        reservation_repository.confirm.side_effect = lambda *a: order.append("confirm") or {"id": "r1"}
    return space_repository, vehicle_repository, tariff_repository, reservation_repository


def make_service(cache=None, order=None):
    repositories = make_repositories(order)
    service = ReservationServiceImpl(*repositories, cache=cache)
    return service, repositories[3]


def make_create_data():
    return SimpleNamespace(
        space_id="s1", vehicle_id="v1", tariff_id="t1", starts_at=STARTS_AT, ends_at=ENDS_AT,
        idempotency_key="idem-12345678",
        model_dump=lambda: {
            "space_id": "s1", "vehicle_id": "v1", "tariff_id": "t1", "starts_at": STARTS_AT,
            "ends_at": ENDS_AT, "idempotency_key": "idem-12345678",
        },
    )


@pytest.mark.asyncio
async def test_create_stores_pending_and_tracks_confirm_deadline():
    cache = FakeCache()
    service, repository = make_service(cache)

    result = await service.create(make_create_data(), USER)

    assert result["status"] == "pending"
    assert repository.create.await_args.args[0]["status"] == "pending"
    assert cache.tracked[(ALERT_RESERVATIONS_ZSET, "r1")] == pytest.approx((STARTS_AT + GRACE).timestamp())


@pytest.mark.asyncio
async def test_confirm_moves_pending_to_confirmed_and_untracks():
    cache = FakeCache()
    service, repository = make_service(cache)
    repository.confirm.return_value = {"id": "r1", "status": "confirmed"}

    result = await service.confirm("r1", USER)

    assert result == {"id": "r1", "status": "confirmed"}
    repository.confirm.assert_awaited_once_with("r1", "u1")
    assert cache.untracked == [(ALERT_RESERVATIONS_ZSET, "r1")]


@pytest.mark.asyncio
async def test_confirm_not_pending_or_not_owned_is_not_found():
    cache = FakeCache()
    service, repository = make_service(cache)
    repository.confirm.return_value = None

    with pytest.raises(ReservationError) as error:
        await service.confirm("r1", USER)

    assert error.value.status_code == 404
    assert cache.untracked == []


@pytest.mark.asyncio
async def test_confirm_invalid_id_is_not_found():
    service, repository = make_service()
    repository.confirm.side_effect = ValueError("Identificador inválido")

    with pytest.raises(ReservationError) as error:
        await service.confirm("no-es-un-id", USER)

    assert error.value.status_code == 404


@pytest.mark.asyncio
async def test_cancel_untracks_reservation_from_pending_or_confirmed():
    cache = FakeCache()
    service, repository = make_service(cache)
    repository.cancel.return_value = {"id": "r1", "status": "cancelled"}

    result = await service.cancel("r1", USER)

    assert result == {"id": "r1", "status": "cancelled"}
    repository.cancel.assert_awaited_once_with("r1", "u1")
    assert cache.untracked == [(ALERT_RESERVATIONS_ZSET, "r1")]


@pytest.mark.asyncio
async def test_expire_overdue_runs_before_create_list_and_confirm():
    order = []
    service, repository = make_service(order=order)

    await service.create(make_create_data(), USER)
    await service.list_mine(USER)
    await service.confirm("r1", USER)

    assert order == ["expire", "create", "expire", "list", "expire", "confirm"]


@pytest.mark.asyncio
async def test_expire_overdue_expires_pending_past_grace_and_untracks_ids():
    cache = FakeCache()
    service, repository = make_service(cache)
    repository.expire_overdue.return_value = [{"id": "r7", "parking_id": "p1", "user_id": "u1"}, {"id": "r8", "parking_id": "p1", "user_id": "u2"}]

    await service.expire_overdue()

    starts_before = repository.expire_overdue.await_args.args[0]
    assert abs((starts_before - (datetime.now(timezone.utc) - GRACE)).total_seconds()) < 5
    assert cache.untracked == [(ALERT_RESERVATIONS_ZSET, "r7"), (ALERT_RESERVATIONS_ZSET, "r8")]


@pytest.mark.asyncio
async def test_reservation_rules_work_without_cache():
    service, repository = make_service(cache=None)
    repository.confirm.return_value = {"id": "r1", "status": "confirmed"}
    repository.cancel.return_value = {"id": "r1", "status": "cancelled"}
    repository.expire_overdue.return_value = [{"id": "r7", "parking_id": "p1", "user_id": "u1"}]

    created = await service.create(make_create_data(), USER)
    await service.list_mine(USER)
    confirmed = await service.confirm("r1", USER)
    cancelled = await service.cancel("r1", USER)
    await service.expire_overdue()

    assert created["status"] == "pending"
    assert confirmed["status"] == "confirmed"
    assert cancelled["status"] == "cancelled"


@pytest.mark.asyncio
async def test_mongo_cancel_returns_none_when_reservation_is_already_cancelled(monkeypatch):
    from app.repositories.reservations import mongo_reservation_repository as module

    collection = AsyncMock()
    collection.find_one_and_update.return_value = None  # nothing pending/confirmed matched
    collection.find_one.return_value = {"_id": "x", "status": "cancelled"}  # it exists, already cancelled
    repository = module.MongoReservationRepository()
    monkeypatch.setattr(repository, "collection", lambda: collection)

    assert await repository.cancel("a" * 24, "b" * 24) is None

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.dependencies import get_tariff_service
from app.main import app
from app.repositories.tariffs.mongo_tariff_repository import MongoTariffRepository
from app.services.tariffservice.tariff_errors import TariffParkingNotFoundError
from app.services.tariffservice.tariff_service_impl import TariffServiceImpl

PARKING_ID = "a" * 24
OTHER_PARKING_ID = "b" * 24
MANAGER = {"id": "c" * 24, "role": "manager"}
PLAIN_USER = {"id": "d" * 24, "role": "user"}
NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)
TARIFF = {
    "id": "e" * 24, "parking_id": PARKING_ID, "name": "Hora carro", "vehicle_type": "carro",
    "currency": "COP", "hourly_rate": "3000", "reservation_rate": "0", "billing_increment_minutes": 60,
    "active": True, "created_at": NOW, "updated_at": NOW,
}
BODY = {"name": "Hora carro", "vehicle_type": "carro", "hourly_rate": "3000"}


@pytest.fixture
def client_as():
    parkings = AsyncMock()
    parkings.find_by_id.return_value = {"id": PARKING_ID}
    tariffs = AsyncMock()
    tariffs.create.return_value = TARIFF
    tariffs.find_all.return_value = [TARIFF]

    def make(user):
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_tariff_service] = lambda: TariffServiceImpl(parkings, tariffs)
        return TestClient(app), tariffs

    yield make
    app.dependency_overrides.clear()


def test_nested_create_without_body_parking_id_uses_path(client_as):
    client, tariffs = client_as(MANAGER)
    response = client.post(f"/api/v1/parkings/{PARKING_ID}/tariffs", json=BODY)
    assert response.status_code == 201
    assert tariffs.create.await_args.args[0]["parking_id"] == PARKING_ID


def test_nested_create_with_mismatching_body_parking_id_is_422(client_as):
    client, tariffs = client_as(MANAGER)
    response = client.post(f"/api/v1/parkings/{PARKING_ID}/tariffs", json={**BODY, "parking_id": OTHER_PARKING_ID})
    assert response.status_code == 422
    assert "parking_id" in response.json()["detail"]
    tariffs.create.assert_not_awaited()


def test_root_create_with_parking_id_is_201(client_as):
    client, tariffs = client_as(MANAGER)
    response = client.post("/api/v1/tariffs", json={**BODY, "parking_id": PARKING_ID})
    assert response.status_code == 201
    assert tariffs.create.await_args.args[0]["parking_id"] == PARKING_ID


def test_root_create_without_parking_id_is_422(client_as):
    client, tariffs = client_as(MANAGER)
    assert client.post("/api/v1/tariffs", json=BODY).status_code == 422
    tariffs.create.assert_not_awaited()


def test_root_create_unknown_parking_is_404(client_as):
    client, tariffs = client_as(MANAGER)
    app.dependency_overrides[get_tariff_service] = lambda: TariffServiceImpl(
        AsyncMock(find_by_id=AsyncMock(return_value=None)), tariffs)
    assert client.post("/api/v1/tariffs", json={**BODY, "parking_id": PARKING_ID}).status_code == 404


@pytest.mark.parametrize("url, json_body", [
    (f"/api/v1/parkings/{PARKING_ID}/tariffs", BODY),
    ("/api/v1/tariffs", {**BODY, "parking_id": PARKING_ID}),
])
def test_plain_user_cannot_create_tariff(client_as, url, json_body):
    client, tariffs = client_as(PLAIN_USER)
    assert client.post(url, json=json_body).status_code == 403
    tariffs.create.assert_not_awaited()


def test_root_list_passes_filters_to_repository(client_as):
    client, tariffs = client_as(PLAIN_USER)
    response = client.get(f"/api/v1/tariffs?parking_id={PARKING_ID}&vehicle_type=carro&active=true")
    assert response.status_code == 200
    assert response.json()[0]["id"] == TARIFF["id"]
    tariffs.find_all.assert_awaited_once_with(PARKING_ID, "carro", True)


def test_root_list_without_filters_lists_everything(client_as):
    client, tariffs = client_as(PLAIN_USER)
    assert client.get("/api/v1/tariffs").status_code == 200
    tariffs.find_all.assert_awaited_once_with(None, None, None)


def test_root_list_unknown_parking_is_404(client_as):
    client, tariffs = client_as(PLAIN_USER)
    app.dependency_overrides[get_tariff_service] = lambda: TariffServiceImpl(
        AsyncMock(find_by_id=AsyncMock(return_value=None)), tariffs)
    assert client.get(f"/api/v1/tariffs?parking_id={PARKING_ID}").status_code == 404
    tariffs.find_all.assert_not_awaited()


@pytest.mark.asyncio
async def test_service_list_all_without_parking_skips_parking_lookup():
    parkings, tariffs = AsyncMock(), AsyncMock()
    tariffs.find_all.return_value = [TARIFF]
    service = TariffServiceImpl(parkings, tariffs)

    assert await service.list_all(vehicle_type="moto", active=False) == [TARIFF]

    parkings.find_by_id.assert_not_awaited()
    tariffs.find_all.assert_awaited_once_with(None, "moto", False)


@pytest.mark.asyncio
async def test_service_list_all_checks_given_parking():
    parkings, tariffs = AsyncMock(), AsyncMock()
    parkings.find_by_id.return_value = None
    service = TariffServiceImpl(parkings, tariffs)

    with pytest.raises(TariffParkingNotFoundError):
        await service.list_all(parking_id=PARKING_ID)
    tariffs.find_all.assert_not_awaited()


@pytest.mark.asyncio
async def test_mongo_find_all_builds_optional_filters():
    cursor = MagicMock()
    cursor.sort.return_value = _async_iter([])
    collection = MagicMock(find=MagicMock(return_value=cursor))
    repository = MongoTariffRepository()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(MongoTariffRepository, "collection", staticmethod(lambda: collection))
        assert await repository.find_all(PARKING_ID, "carro", True) == []
        assert collection.find.call_args.args[0] == {
            "parking_id": ObjectId(PARKING_ID),
            "vehicle_type": "carro",
            "active": True,
        }
        await repository.find_all()
        assert collection.find.call_args.args[0] == {}


async def _async_iter(items):
    for item in items:
        yield item

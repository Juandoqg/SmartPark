from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.dependencies import get_vehicle_service
from app.main import app

OWNER = {"id": "a" * 24, "role": "user"}
OTHER = {"id": "b" * 24, "role": "user"}
ADMIN = {"id": "c" * 24, "role": "admin"}
VEHICLE = {"id": "d" * 24, "plate": "ABC123", "vehicle_type": "carro", "user_id": OWNER["id"]}
BODY = {"plate": "ABC123", "vehicle_type": "carro", "user_id": OWNER["id"]}


@pytest.fixture
def client_as():
    service = AsyncMock()
    service.create.return_value = VEHICLE
    service.find_by_user.return_value = [VEHICLE]
    service.find_by_id.return_value = VEHICLE
    service.update.return_value = VEHICLE
    service.find_all.return_value = [VEHICLE]

    def make(user):
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_vehicle_service] = lambda: service
        return TestClient(app), service

    yield make
    app.dependency_overrides.clear()


def test_user_creates_own_vehicle(client_as):
    client, service = client_as(OWNER)
    assert client.post("/api/v1/vehicles", json=BODY).status_code == 201
    service.create.assert_awaited_once()


def test_user_cannot_create_vehicle_for_another_user(client_as):
    client, service = client_as(OTHER)
    assert client.post("/api/v1/vehicles", json=BODY).status_code == 403
    service.create.assert_not_awaited()


def test_admin_creates_vehicle_for_any_user(client_as):
    client, _ = client_as(ADMIN)
    assert client.post("/api/v1/vehicles", json=BODY).status_code == 201


def test_user_lists_only_own_vehicles(client_as):
    client, _ = client_as(OWNER)
    assert client.get(f"/api/v1/vehicles/user/{OWNER['id']}").status_code == 200
    assert client.get(f"/api/v1/vehicles/user/{OTHER['id']}").status_code == 403


@pytest.mark.parametrize("method", ["get", "put", "delete"])
def test_owner_can_read_update_delete_own_vehicle(client_as, method):
    client, _ = client_as(OWNER)
    kwargs = {"json": {"plate": "XYZ987"}} if method == "put" else {}
    response = getattr(client, method)(f"/api/v1/vehicles/{VEHICLE['id']}", **kwargs)
    assert response.status_code in (200, 204)


@pytest.mark.parametrize("method", ["get", "put", "delete"])
def test_other_user_cannot_touch_vehicle(client_as, method):
    client, service = client_as(OTHER)
    kwargs = {"json": {"plate": "XYZ987"}} if method == "put" else {}
    response = getattr(client, method)(f"/api/v1/vehicles/{VEHICLE['id']}", **kwargs)
    assert response.status_code == 403
    service.update.assert_not_awaited()
    service.delete.assert_not_awaited()


def test_owner_cannot_transfer_vehicle_to_another_user(client_as):
    client, service = client_as(OWNER)
    response = client.put(f"/api/v1/vehicles/{VEHICLE['id']}", json={"user_id": OTHER["id"]})
    assert response.status_code == 403
    service.update.assert_not_awaited()


def test_listing_all_vehicles_stays_admin_only(client_as):
    client, _ = client_as(OWNER)
    assert client.get("/api/v1/vehicles").status_code == 403
    admin_client, _ = client_as(ADMIN)
    assert admin_client.get("/api/v1/vehicles").status_code == 200

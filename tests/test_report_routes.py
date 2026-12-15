import csv
import io
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.dependencies import get_report_service
from app.main import app
from app.services.reportservice.report_errors import ReportError

PARKING_ID = "a" * 24
MANAGER = {"id": "b" * 24, "role": "manager"}
PLAIN_USER = {"id": "c" * 24, "role": "user"}
ROWS = [{
    "parking_id": PARKING_ID,
    "parking_name": "Sede Centro",
    "city": "Medellín",
    "total_spaces": 10,
    "by_status": {"available": 4, "occupied": 2, "reserved": 1, "out_of_service": 3},
    "occupancy_rate": 28.57,
}]
HEADER = [
    "parking_id", "parking_name", "city", "total_spaces",
    "available", "occupied", "reserved", "out_of_service", "occupancy_rate",
]


@pytest.fixture
def client_as():
    service = AsyncMock()
    service.occupancy.return_value = ROWS

    def make(user):
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_report_service] = lambda: service
        return TestClient(app), service

    yield make
    app.dependency_overrides.clear()


def _csv_rows(response):
    return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))


def test_occupancy_export_returns_downloadable_csv(client_as):
    client, service = client_as(MANAGER)

    response = client.get("/api/v1/reports/occupancy/export")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == 'attachment; filename="ocupacion.csv"'
    assert _csv_rows(response) == [
        HEADER,
        [PARKING_ID, "Sede Centro", "Medellín", "10", "4", "2", "1", "3", "28.57"],
    ]
    service.occupancy.assert_awaited_once_with(parking_id=None)


def test_occupancy_export_forwards_parking_filter(client_as):
    client, service = client_as(MANAGER)

    response = client.get(f"/api/v1/reports/occupancy/export?parking_id={PARKING_ID}")

    assert response.status_code == 200
    service.occupancy.assert_awaited_once_with(parking_id=PARKING_ID)


def test_occupancy_export_requires_manager(client_as):
    client, service = client_as(PLAIN_USER)

    assert client.get("/api/v1/reports/occupancy/export").status_code == 403
    service.occupancy.assert_not_awaited()


def test_occupancy_export_without_rows_returns_only_header(client_as):
    client, service = client_as(MANAGER)
    service.occupancy.return_value = []

    response = client.get("/api/v1/reports/occupancy/export")

    assert response.status_code == 200
    assert _csv_rows(response) == [HEADER]


def test_occupancy_export_maps_report_errors(client_as):
    client, service = client_as(MANAGER)
    service.occupancy.side_effect = ReportError("Identificador inválido", 422)

    response = client.get("/api/v1/reports/occupancy/export?parking_id=no-es-un-id")

    assert response.status_code == 422
    assert response.json()["detail"] == "Identificador inválido"

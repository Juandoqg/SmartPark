"""Registration and query of parkings, spaces and vehicles, with ownership rules."""

import uuid

import pytest

from tests.integration.support import (
    PREFIX, auth, available_count, create_parking, create_user, create_vehicle, ok, space_status,
)

pytestmark = pytest.mark.integration


def test_parking_and_spaces_are_registered_and_listed(api, backend, staff):
    parking = create_parking(api, staff, spaces=3)
    admin = auth(staff["admin"])

    detail = ok(api.get(f"{PREFIX}/parkings/{parking.id}", headers=admin)).json()
    assert detail["name"].startswith("Sede ")
    assert detail["city"] == "Bogota"
    assert parking.id in {item["id"] for item in ok(api.get(f"{PREFIX}/parkings", headers=admin)).json()}

    spaces = ok(api.get(f"{PREFIX}/parkings/{parking.id}/spaces", headers=admin)).json()
    assert sorted(space["space_code"] for space in spaces) == ["S001", "S002", "S003"]
    assert {space["zone_name"] for space in spaces} == {"Zona Norte"}
    assert {space["status"] for space in spaces} == {"available"}


def test_space_status_changes_are_visible_in_listing_and_filters(api, backend, staff):
    parking = create_parking(api, staff, spaces=3)
    admin = auth(staff["admin"])
    ok(api.patch(f"{PREFIX}/parking-spaces/{parking.spaces[0]}", headers=admin, json={"status": "out_of_service"}))

    out = ok(api.get(f"{PREFIX}/parkings/{parking.id}/spaces", headers=admin,
                     params={"status": "out_of_service"})).json()
    assert [space["id"] for space in out] == [parking.spaces[0]]
    assert space_status(api, staff, parking.spaces[0]) == "out_of_service"
    assert available_count(api, staff, parking) == 2


def test_unknown_parking_is_not_found(api, backend, staff):
    missing = "0" * 24 if backend == "mongodb" else str(uuid.uuid4())
    response = api.get(f"{PREFIX}/parkings/{missing}", headers=auth(staff["admin"]))
    assert response.status_code == 404


def test_users_register_and_list_only_their_own_vehicles(api, backend, staff):
    owner = create_user(api)
    other = create_user(api)
    vehicle_id = create_vehicle(api, owner)

    listed = ok(api.get(f"{PREFIX}/vehicles/user/{owner['id']}", headers=auth(owner["token"]))).json()
    assert [vehicle["id"] for vehicle in listed] == [vehicle_id]
    detail = ok(api.get(f"{PREFIX}/vehicles/{vehicle_id}", headers=auth(owner["token"]))).json()
    assert detail["plate"].startswith("IT") and detail["vehicle_type"] == "carro"

    # S16: a user cannot read or register vehicles of another user.
    assert api.get(f"{PREFIX}/vehicles/{vehicle_id}", headers=auth(other["token"])).status_code == 403
    forbidden = api.post(f"{PREFIX}/vehicles", headers=auth(other["token"]),
                         json={"plate": "IT000001", "vehicle_type": "carro", "user_id": owner["id"]})
    assert forbidden.status_code == 403


def test_invalid_plate_is_rejected_before_storage(api, backend, staff):
    owner = create_user(api)
    response = api.post(f"{PREFIX}/vehicles", headers=auth(owner["token"]),
                        json={"plate": "no valida!", "vehicle_type": "carro", "user_id": owner["id"]})
    assert response.status_code == 422

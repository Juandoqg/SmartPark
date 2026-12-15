"""Helpers for the integration suite: API calls, direct database edits and Redis access."""

import asyncio
import os
import secrets
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import asyncpg
import redis
from bson import ObjectId
from pymongo import MongoClient

PREFIX = "/api/v1"
ADMIN_EMAIL = "it.admin@smartpark-it.com"
ADMIN_PASSWORD = "AdminIt#2026"
USER_PASSWORD = "UserIt#2026"
DOMAIN = "smartpark-it.com"


def utc_now():
    return datetime.now(timezone.utc)


def token_hex(nbytes=4):
    return secrets.token_hex(nbytes)


def idem_key():
    return uuid.uuid4().hex


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def ok(response, status=200):
    assert response.status_code == status, (
        f"{response.request.method} {response.request.url.path} -> {response.status_code}: {response.text}"
    )
    return response


def configure(backend):
    """Point the app at `backend` for the next TestClient start.

    `app.config.settings.settings` is a singleton that other modules hold by reference, so the
    fresh values are copied into that same object instead of reloading modules.
    """
    from app.config.settings import Settings, settings

    os.environ["DATABASE_BACKEND"] = backend
    fresh = Settings()
    for name in Settings.model_fields:
        setattr(settings, name, getattr(fresh, name))


def login(api, email, password=USER_PASSWORD):
    response = api.post(f"{PREFIX}/auth/login", data={"username": email, "password": password})
    return ok(response).json()["access_token"]


def _user_body(email, password):
    return {"full_name": "Usuario Integracion", "email": email, "phone": "3001234567", "password": password}


def create_user(api, email=None):
    email = email or f"it.{token_hex()}@{DOMAIN}"
    body = ok(api.post(f"{PREFIX}/users", json=_user_body(email, USER_PASSWORD)), 201).json()
    return {"id": body["id"], "email": email, "token": login(api, email)}


def create_manager(api, admin_token):
    user = create_user(api)
    ok(api.put(f"{PREFIX}/users/{user['id']}", headers=auth(admin_token), json={"role": "manager"}))
    return login(api, user["email"])


def staff(api):
    """Admin and manager tokens. The admin is promoted by the ADMIN_EMAIL bootstrap."""
    # Duplicate-email 409 is expected when another module already created the admin.
    api.post(f"{PREFIX}/users", json=_user_body(ADMIN_EMAIL, ADMIN_PASSWORD))
    admin = login(api, ADMIN_EMAIL, ADMIN_PASSWORD)
    return {"admin": admin, "manager": create_manager(api, admin)}


@dataclass(frozen=True)
class Parking:
    id: str
    tariff_id: str
    spaces: tuple


def create_parking(api, staff_tokens, *, spaces=3, hourly="3500.00", increment=60, reservation_rate="1000.00"):
    admin = staff_tokens["admin"]
    body = {
        "name": f"Sede {token_hex(3)}",
        "address": "Calle 10 # 20-30",
        "city": "Bogota",
        "zones": [{"zone_id": "z1", "name": "Zona Norte", "level": 1}],
    }
    pid = ok(api.post(f"{PREFIX}/parkings", headers=auth(admin), json=body), 201).json()["id"]
    tariff = ok(api.post(f"{PREFIX}/tariffs", headers=auth(staff_tokens["manager"]), json={
        "parking_id": pid, "name": "Carro hora", "vehicle_type": "carro",
        "hourly_rate": hourly, "reservation_rate": reservation_rate, "billing_increment_minutes": increment,
    }), 201).json()
    space_ids = tuple(
        ok(api.post(f"{PREFIX}/parkings/{pid}/spaces", headers=auth(admin), json={
            "zone_id": "z1", "space_code": f"S{number:03d}", "allowed_vehicle_types": ["carro"], "status": "available",
        }), 201).json()["id"]
        for number in range(1, spaces + 1)
    )
    return Parking(pid, tariff["id"], space_ids)


def create_vehicle(api, owner, vehicle_type="carro"):
    plate = "IT" + token_hex(3).upper()
    body = {"plate": plate, "vehicle_type": vehicle_type, "user_id": owner["id"]}
    return ok(api.post(f"{PREFIX}/vehicles", headers=auth(owner["token"]), json=body), 201).json()["id"]


def enter(api, token, parking, space_id, vehicle_id, **extra):
    body = {
        "parking_id": parking.id, "space_id": space_id, "vehicle_id": vehicle_id,
        "tariff_id": parking.tariff_id, "idempotency_key": idem_key(), **extra,
    }
    return api.post(f"{PREFIX}/sessions/entry", headers=auth(token), json=body)


def exit_session(api, token, session_id):
    return api.post(f"{PREFIX}/sessions/{session_id}/exit", headers=auth(token))


def reserve(api, token, parking, space_id, vehicle_id, *, start=None, hours=2):
    start = start or utc_now() + timedelta(hours=1)
    body = {
        "space_id": space_id, "vehicle_id": vehicle_id, "tariff_id": parking.tariff_id,
        "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=hours)).isoformat(),
        "idempotency_key": idem_key(),
    }
    return api.post(f"{PREFIX}/reservations", headers=auth(token), json=body)


def available_count(api, staff_tokens, parking):
    response = api.get(f"{PREFIX}/parkings/{parking.id}/availability", headers=auth(staff_tokens["admin"]))
    return ok(response).json()["available_count"]


def space_status(api, staff_tokens, space_id):
    return ok(api.get(f"{PREFIX}/parking-spaces/{space_id}", headers=auth(staff_tokens["admin"]))).json()["status"]


def run_concurrently(calls):
    """Start every zero-argument callable at the same moment and return the results in order."""
    barrier = threading.Barrier(len(calls))

    def gated(call):
        barrier.wait()
        return call()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        futures = [pool.submit(gated, call) for call in calls]
        return [future.result() for future in futures]


# Direct database access, used only to set up time-dependent state and to count rows.

@lru_cache(maxsize=1)
def _mongo():
    return MongoClient(os.environ["MONGODB_URL"], tz_aware=True)[os.environ["MONGODB_DATABASE"]]


async def _pg(sql, *args, fetch=False):
    connection = await asyncpg.connect(os.environ["POSTGRES_URL"])
    try:
        if fetch:
            return await connection.fetchval(sql, *args)
        await connection.execute(sql, *args)
    finally:
        await connection.close()


def set_fields(backend, table, row_id, **values):
    """Overwrite columns of one row directly, bypassing the API (e.g. to age a session or reservation)."""
    if backend == "mongodb":
        _mongo()[table].update_one({"_id": ObjectId(row_id)}, {"$set": values})
        return
    assignments = ", ".join(f"{column} = ${index}" for index, column in enumerate(values, start=1))
    sql = f"UPDATE {table} SET {assignments} WHERE id = ${len(values) + 1}::uuid"
    asyncio.run(_pg(sql, *values.values(), row_id))


def count_rows(backend, table, **filters):
    if backend == "mongodb":
        query = {key: ObjectId(value) if key.endswith("_id") else value for key, value in filters.items()}
        return _mongo()[table].count_documents(query)
    clauses = " AND ".join(
        f"{key} = ${index}{'::uuid' if key.endswith('_id') else ''}" for index, key in enumerate(filters, start=1)
    )
    return asyncio.run(_pg(f"SELECT count(*) FROM {table} WHERE {clauses}", *filters.values(), fetch=True))


def redis_client():
    return redis.Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)

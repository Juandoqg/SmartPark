#!/usr/bin/env python3
"""Seed the same SmartPark dataset through the HTTP API, for any backend.

Usage: seed.py --base-url http://127.0.0.1:8000 --out <scratch>/seed.json

Env: ADMIN_EMAIL (admin bootstrap, the app promotes it on creation),
     PERF_ADMIN_PASSWORD (password for that admin account).
Writes the ids and tokens the k6 scripts need as JSON to --out.
"""
import argparse
import json
import os
import uuid
from datetime import datetime, timedelta, timezone

import httpx

USER_PASSWORD = "PerfUser#2026"
N_USERS = 20
N_PARKINGS = 2
SPACES_PER_PARKING = 40
WRITE_POOL = 30          # one space + vehicle per k6 VU in write.js (VUS must be <= WRITE_POOL)
PAID_SESSIONS = 10       # closed, exited and paid sessions in parking 2 (spaces 0..9)
RESERVATIONS = 10        # pending reservations in parking 2 (spaces 10..19)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    client = httpx.Client(base_url=args.base_url.rstrip("/") + "/api/v1", timeout=30)

    def call(method, path, token=None, **kwargs):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response = client.request(method, path, headers=headers, **kwargs)
        if response.status_code >= 400:
            raise SystemExit(f"{method} {path} -> {response.status_code}: {response.text[:300]}")
        return response.json()

    def login(email, password):
        response = client.post("/auth/login", data={"username": email, "password": password})
        if response.status_code != 200:
            raise SystemExit(f"login {email} -> {response.status_code}: {response.text[:200]}")
        return response.json()["access_token"]

    def create_user(index, full_name, email, password):
        return call("POST", "/users", json={
            "full_name": full_name,
            "email": email,
            "phone": f"+57 300 {index // 1000:03d} {index % 10000:04d}",
            "password": password,
        })

    # Admin bootstrap: the app assigns role=admin to the account whose email equals ADMIN_EMAIL.
    admin_email = os.environ["ADMIN_EMAIL"].strip().lower()
    admin_password = os.environ["PERF_ADMIN_PASSWORD"]
    admin = create_user(0, "Administrador Perf", admin_email, admin_password)
    admin_token = login(admin_email, admin_password)

    manager_email = "perf.manager@smartpark-perf.com"
    manager = create_user(1, "Gerente Perf", manager_email, USER_PASSWORD)
    call("PUT", f"/users/{manager['id']}", admin_token, json={"role": "manager"})
    manager_token = login(manager_email, USER_PASSWORD)

    users = []
    for i in range(N_USERS):
        email = f"perf.user{i:02d}@smartpark-perf.com"
        user = create_user(10 + i, f"Usuario Perf {i:02d}", email, USER_PASSWORD)
        users.append({"id": user["id"], "email": email, "token": login(email, USER_PASSWORD)})

    parkings = []
    write_pool = []
    plate_counter = 0
    for p in range(N_PARKINGS):
        parking = call("POST", "/parkings", admin_token, json={
            "name": f"Sede Perf {p + 1}",
            "address": f"Calle {p + 1} # 10-{p + 1}0 perf",
            "city": "Bogota",
            "zones": [
                {"zone_id": "z1", "name": "Zona Norte", "level": 1},
                {"zone_id": "z2", "name": "Zona Sur", "level": 2},
            ],
        })
        pid = parking["id"]
        # TariffCreate also requires parking_id in the body (app defect, see docs/performance.md).
        carro = call("POST", f"/parkings/{pid}/tariffs", manager_token, json={
            "parking_id": pid, "name": "Carro hora", "vehicle_type": "carro",
            "hourly_rate": "3500.00", "reservation_rate": "1000.00",
        })
        moto = call("POST", f"/parkings/{pid}/tariffs", manager_token, json={
            "parking_id": pid, "name": "Moto hora", "vehicle_type": "moto",
            "hourly_rate": "1500.00", "reservation_rate": "500.00",
        })
        for n in range(SPACES_PER_PARKING):
            allowed = ["carro", "moto"] if n % 4 == 0 else ["carro"]
            call("POST", f"/parkings/{pid}/spaces", admin_token, json={
                "zone_id": "z1" if n % 2 == 0 else "z2",
                "space_code": f"P{p + 1}-{n + 1:03d}",
                "allowed_vehicle_types": allowed,
                "status": "available",
            })
        parkings.append({"id": pid, "carro_tariff_id": carro["id"], "moto_tariff_id": moto["id"]})

    # Spaces are created in order; fetch them back to know their ids.
    space_ids = {}
    for parking in parkings:
        spaces = call("GET", f"/parkings/{parking['id']}/spaces", admin_token)
        space_ids[parking["id"]] = [s["id"] for s in sorted(spaces, key=lambda s: s["space_code"])]

    def make_vehicle(owner_id):
        nonlocal plate_counter
        plate_counter += 1
        return call("POST", "/vehicles", admin_token, json={
            "plate": f"PF{plate_counter:04d}", "vehicle_type": "carro", "user_id": owner_id,
        })["id"]

    user_vehicles = [make_vehicle(u["id"]) for u in users]
    admin_vehicles = [make_vehicle(admin["id"]) for _ in range(WRITE_POOL)]

    p1, p2 = parkings[0], parkings[1]
    for slot in range(WRITE_POOL):
        write_pool.append({
            "parking_id": p1["id"],
            "space_id": space_ids[p1["id"]][slot],
            "vehicle_id": admin_vehicles[slot],
            "tariff_id": p1["carro_tariff_id"],
        })

    # Closed and paid sessions in parking 2 (spaces 0..9), each by its own user.
    paid_sessions = 0
    payments_supported = True
    for i in range(PAID_SESSIONS):
        user = users[i]
        session = call("POST", "/sessions/entry", user["token"], json={
            "parking_id": p2["id"],
            "space_id": space_ids[p2["id"]][i],
            "vehicle_id": user_vehicles[i],
            "tariff_id": p2["carro_tariff_id"],
            "idempotency_key": uuid.uuid4().hex,
        })
        exited = call("POST", f"/sessions/{session['id']}/exit", user["token"])
        # Payments are MongoDB-only (spec G2): on PostgreSQL the endpoint answers 501 and the
        # sessions stay closed without a payment record.
        response = client.post(f"/sessions/{exited['id']}/payments", headers={"Authorization": f"Bearer {user['token']}"}, json={
            "method": ["cash", "card", "transfer"][i % 3],
            "idempotency_key": uuid.uuid4().hex,
        })
        if response.status_code == 501:
            payments_supported = False
        elif response.status_code >= 400:
            raise SystemExit(f"payment -> {response.status_code}: {response.text[:300]}")
        else:
            paid_sessions += 1

    # Pending reservations in parking 2 (spaces 10..19) for the users 10..19.
    reservation_users = users[N_USERS - RESERVATIONS:]
    now = datetime.now(timezone.utc)
    reservations = 0
    for i in range(RESERVATIONS):
        owner_index = N_USERS - RESERVATIONS + i
        starts = now + timedelta(hours=3 + i)
        call("POST", "/reservations", users[owner_index]["token"], json={
            "space_id": space_ids[p2["id"]][10 + i],
            "vehicle_id": user_vehicles[owner_index],
            "tariff_id": p2["carro_tariff_id"],
            "starts_at": starts.isoformat(),
            "ends_at": (starts + timedelta(hours=1)).isoformat(),
            "idempotency_key": uuid.uuid4().hex,
        })
        reservations += 1

    report_range = {
        "start": (now - timedelta(days=1)).isoformat(),
        "end": (now + timedelta(days=1)).isoformat(),
    }
    data = {
        "base_url": args.base_url,
        "admin_token": admin_token,
        "manager_token": manager_token,
        "users": [{"id": u["id"], "token": u["token"]} for u in users],
        "reservation_tokens": [u["token"] for u in reservation_users],
        "parkings": parkings,
        "write_pool": write_pool,
        "report_range": report_range,
    }
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    print(json.dumps({
        "seeded": True,
        "users": N_USERS + 2,
        "parkings": N_PARKINGS,
        "spaces": N_PARKINGS * SPACES_PER_PARKING,
        "paid_sessions": paid_sessions,
        "payments_supported": payments_supported,
        "reservations": reservations,
    }))


if __name__ == "__main__":
    main()

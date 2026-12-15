#!/usr/bin/env python3
"""Seed deterministic demo data straight into MongoDB and load the Redis alert ZSETs.

  .venv/bin/python scripts/seed_mongo.py          # first run, or no-op when already seeded
  .venv/bin/python scripts/seed_mongo.py --force  # drop the seeded collections and reseed

DEMO PASSWORDS ARE FOR LOCAL DEMOS ONLY. Never reuse them outside a local stack.
Idempotent: a `seed_meta` marker document makes later runs exit without changes.
Refuses to touch a database that already holds users without the marker (use --force).
"""

import argparse
import asyncio
import hashlib
import math
import random
import sys
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bson import Decimal128, ObjectId  # noqa: E402

from app.config.settings import settings  # noqa: E402
from app.database.mongodb import MongoDB  # noqa: E402
from app.database.redis_cache import ALERT_RESERVATIONS_ZSET, ALERT_SESSIONS_ZSET, RedisCache  # noqa: E402
from app.security import hash_password  # noqa: E402

SEED_ID = "demo-seed"
SEED_VERSION = 1
SEEDED_COLLECTIONS = (
    "users", "vehicles", "parkings", "parking_spaces", "tariffs", "reservations",
    "parking_sessions", "payments", "parking_events", "seed_meta",
)
PASSWORDS = {"admin": "Admin#2026", "manager": "Manager#2026", "user": "Usuario#2026"}
HISTORY_DAYS = 30
UTC_OFFSET_HOURS = 5  # Colombia (UTC-5): history is generated in local time, stored in UTC
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
PLATE_LETTERS = "BCDFGHJKLMNPRSTVWXYZ"
PAYMENT_METHODS = ("cash", "card", "transfer")
KIND_TYPES = {"carro": ("carro",), "mixta": ("carro", "moto"), "bici": ("bicicleta",)}
BASE_TARIFFS = {  # vehicle_type: (hourly_rate, reservation_rate, billing_increment_minutes)
    "carro": (Decimal("3500"), Decimal("2000"), 60),
    "moto": (Decimal("1500"), Decimal("800"), 60),
    "bicicleta": (Decimal("800"), Decimal("0"), 30),
}

DEMO_USERS = (
    ("Administrador SmartPark", "admin@smartpark.com", "admin"),
    ("Gerente de Sede", "manager@smartpark.com", "manager"),
    ("Laura Gómez", "usuario1@smartpark.com", "user"),
    ("Carlos Pérez", "usuario2@smartpark.com", "user"),
    ("Valentina Ríos", "usuario3@smartpark.com", "user"),
    ("Andrés Molina", "usuario4@smartpark.com", "user"),
    ("Paula Ortiz", "usuario5@smartpark.com", "user"),
    ("Felipe Quintero", "usuario6@smartpark.com", "user"),
    ("Daniela Vargas", "usuario7@smartpark.com", "user"),
    ("Mateo Ramírez", "usuario8@smartpark.com", "user"),
    ("Camila Díaz", "usuario9@smartpark.com", "user"),
    ("Sebastián Morales", "usuario10@smartpark.com", "user"),
)

PARKINGS = (
    {"name": "Parqueadero Centro Histórico", "city": "Bogotá", "address": "Carrera 7 # 12-45", "factor": "1.0",
     "zones": (
         {"zone_id": "zona-a", "name": "Zona A", "level": 1, "description": "Carros, sótano principal",
          "kind": "carro", "prefix": "A", "count": 16},
         {"zone_id": "zona-b", "name": "Zona B", "level": 1, "description": "Carros y motos",
          "kind": "mixta", "prefix": "B", "count": 8},
     )},
    {"name": "Parqueadero El Poblado", "city": "Medellín", "address": "Carrera 43A # 7-50", "factor": "1.2",
     "zones": (
         {"zone_id": "zona-s1", "name": "Sótano 1", "level": 1, "description": "Carros",
          "kind": "carro", "prefix": "S1", "count": 14},
         {"zone_id": "zona-s2", "name": "Sótano 2", "level": 2, "description": "Carros y motos",
          "kind": "mixta", "prefix": "S2", "count": 12},
         {"zone_id": "zona-bici", "name": "Bicicleteros", "level": 0, "description": "Bicicletas",
          "kind": "bici", "prefix": "BI", "count": 6},
     )},
    {"name": "Parqueadero Granada", "city": "Cali", "address": "Avenida 6N # 28-10", "factor": "0.9",
     "zones": (
         {"zone_id": "zona-patio", "name": "Patio", "level": 1, "description": "Carros y motos al aire libre",
          "kind": "mixta", "prefix": "P", "count": 10},
         {"zone_id": "zona-cubierta", "name": "Cubierta", "level": 1, "description": "Carros bajo cubierta",
          "kind": "carro", "prefix": "C", "count": 10, "out_of_service": 1},
     )},
)


def _oid(rng):
    return ObjectId(rng.getrandbits(96).to_bytes(12, "big"))


def _d128(value):
    return Decimal128(str(value))


def _fingerprint(key):
    return hashlib.sha256(key.encode()).hexdigest()


def _plate(rng, used, kind):
    while True:
        letters = "".join(rng.choice(PLATE_LETTERS) for _ in range(3))
        tail = f"{rng.randint(0, 999):03d}" if kind == "carro" else f"{rng.randint(0, 99):02d}{rng.choice(PLATE_LETTERS)}"
        plate = letters + tail
        if plate not in used:
            used.add(plate)
            return plate


def billing_for(entry_at, exit_at, hourly_rate, increment_minutes):
    """Same rule as ParkingSessionServiceImpl.exit: (duration_minutes, total_amount)."""
    elapsed_seconds = max(0, (exit_at - entry_at).total_seconds())
    duration = max(1, math.ceil(elapsed_seconds / 60))
    billed_increments = math.ceil(duration / increment_minutes)
    total = (Decimal(str(hourly_rate)) * billed_increments * Decimal(increment_minutes) / Decimal(60)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return duration, total


CANCELLATION_REASONS = ("Cambio de planes", "El vehículo ya no estará disponible", "Reserva hecha por error")


def reservation_estimate(starts_at, ends_at, reservation_rate, hourly_rate, increment_minutes):
    """Same rule as ReservationServiceImpl.create (estimated_total)."""
    increments = math.ceil((ends_at - starts_at).total_seconds() / 60 / increment_minutes)
    return Decimal(str(reservation_rate)) + Decimal(str(hourly_rate)) * increments * Decimal(increment_minutes) / Decimal(60)


def alert_members(reservations, sessions, grace_minutes):
    """Redis ZSET members/scores exactly as the app tracks them."""
    return {
        ALERT_RESERVATIONS_ZSET: {
            str(r["_id"]): (r["starts_at"] + timedelta(minutes=grace_minutes)).timestamp()
            for r in reservations if r["status"] == "pending"
        },
        ALERT_SESSIONS_ZSET: {
            str(s["_id"]): s["entry_at"].timestamp() for s in sessions if s["status"] == "active"
        },
    }


def build_dataset(now, hashes):
    """Deterministic demo data (random.Random(42)). `hashes` maps role -> password hash."""
    now = now.astimezone(timezone.utc).replace(second=0, microsecond=0)
    rng = random.Random(42)
    created_base = now - timedelta(days=60)
    users, vehicles, parkings, spaces, tariffs = [], [], [], [], []
    sessions, payments, events, reservations = [], [], [], []
    tariff_by, spaces_by_parking, vehicles_by_user, busy, users_by_id = {}, {}, {}, {}, {}
    counter = {"session": 0, "payment": 0, "reservation": 0}

    for index, (name, email, role) in enumerate(DEMO_USERS):
        user = {"_id": _oid(rng), "full_name": name, "email": email, "phone": f"+57 300 {index + 1:03d} {1000 + index:04d}",
                "role": role, "password_hash": hashes[role], "created_at": created_base}
        users.append(user)
        users_by_id[user["_id"]] = user
    by_email = {u["email"]: u for u in users}
    manager = by_email["manager@smartpark.com"]
    usuarios = [by_email[f"usuario{n}@smartpark.com"] for n in (1, 2, 3)]
    owners = [u for u in users if u["role"] in ("user", "manager")]

    plates = set()
    for owner in owners:
        kinds = ["carro"]
        if rng.random() < 0.4 or owner["email"] == "usuario1@smartpark.com":
            kinds.append("moto")
        if rng.random() < 0.3:
            kinds.append("bicicleta")
        vehicles_by_user[owner["_id"]] = []
        for kind in kinds:
            vehicle = {"_id": _oid(rng), "vehicle_type": kind, "user_id": owner["_id"], "created_at": created_base}
            if kind != "bicicleta":
                vehicle["plate"] = _plate(rng, plates, kind)
            vehicles.append(vehicle)
            vehicles_by_user[owner["_id"]].append(vehicle)

    for config in PARKINGS:
        parking_id = _oid(rng)
        parkings.append({
            "_id": parking_id, "name": config["name"], "address": config["address"], "city": config["city"],
            "zones": [{"zone_id": z["zone_id"], "name": z["name"], "level": z["level"], "description": z["description"]}
                      for z in config["zones"]],
            "created_at": created_base, "updated_at": created_base,
        })
        spaces_by_parking[parking_id] = []
        for zone in config["zones"]:
            for number in range(1, zone["count"] + 1):
                out = number > zone["count"] - zone.get("out_of_service", 0)
                space = {"_id": _oid(rng), "parking_id": parking_id, "zone_id": zone["zone_id"], "zone_name": zone["name"],
                         "space_code": f"{zone['prefix']}-{number:02d}", "allowed_vehicle_types": list(KIND_TYPES[zone["kind"]]),
                         "status": "out_of_service" if out else "available", "created_at": created_base, "updated_at": created_base}
                spaces.append(space)
                spaces_by_parking[parking_id].append(space)
        factor = Decimal(config["factor"])
        for kind, (hourly, reservation, increment) in BASE_TARIFFS.items():
            hourly_rate = (hourly * factor).quantize(Decimal("0.01"))
            reservation_rate = (reservation * factor).quantize(Decimal("0.01"))
            tariff = {"_id": _oid(rng), "parking_id": parking_id, "name": f"{kind.capitalize()} hora", "vehicle_type": kind,
                      "hourly": hourly_rate, "reservation": reservation_rate, "inc": increment}
            tariffs.append({"_id": tariff["_id"], "parking_id": parking_id, "name": tariff["name"], "vehicle_type": kind,
                            "currency": "COP", "hourly_rate": _d128(hourly_rate), "reservation_rate": _d128(reservation_rate),
                            "billing_increment_minutes": increment, "active": True,
                            "created_at": created_base, "updated_at": created_base})
            tariff_by[(parking_id, kind)] = tariff

    def snapshot(tariff):
        return {"name": tariff["name"], "vehicle_type": tariff["vehicle_type"], "currency": "COP",
                "hourly_rate": _d128(tariff["hourly"]), "reservation_rate": _d128(tariff["reservation"]),
                "billing_increment_minutes": tariff["inc"]}

    def event(kind, parking_id, entity_id, user_id, created_at, payload):
        events.append({"_id": _oid(rng), "type": kind, "parking_id": str(parking_id), "entity_id": str(entity_id),
                       "user_id": str(user_id), "payload": payload, "created_at": created_at})

    def pick_space(parking_id, vehicle_type, not_before=None):
        candidates = [s for s in spaces_by_parking[parking_id]
                      if vehicle_type in s["allowed_vehicle_types"] and s["status"] == "available"
                      and (not_before is None or busy.get(s["_id"], EPOCH) <= not_before)]
        return rng.choice(candidates) if candidates else None

    def open_session(space, vehicle, entry_at, created_by):
        counter["session"] += 1
        tariff = tariff_by[(space["parking_id"], vehicle["vehicle_type"])]
        key = f"seed-session-{counter['session']:05d}"
        session = {"_id": _oid(rng), "parking_id": space["parking_id"], "space_id": space["_id"],
                   "user_id": vehicle["user_id"], "created_by": created_by["_id"], "vehicle_id": vehicle["_id"],
                   "tariff_id": tariff["_id"], "tariff_snapshot": snapshot(tariff), "entry_at": entry_at,
                   "exit_at": None, "duration_minutes": None, "total_amount": None, "status": "active",
                   "payment_status": "pending", "idempotency_key": key, "request_fingerprint": _fingerprint(key),
                   "created_at": entry_at, "updated_at": entry_at}
        event("session.entry", space["parking_id"], session["_id"], created_by["_id"], entry_at,
              {"space_id": str(space["_id"]), "vehicle_id": str(vehicle["_id"])})
        return session, tariff

    def close_session(session, tariff, exit_at):
        duration, total = billing_for(session["entry_at"], exit_at, tariff["hourly"], tariff["inc"])
        session.update(exit_at=exit_at, duration_minutes=duration, total_amount=_d128(total),
                       status="completed", updated_at=exit_at)
        event("session.exit", session["parking_id"], session["_id"], session["created_by"], exit_at,
              {"duration_minutes": duration, "total_amount": str(total)})
        sessions.append(session)
        busy[session["space_id"]] = exit_at
        if rng.random() < 0.9:
            paid_at = exit_at + timedelta(minutes=rng.randint(1, 20))
            method = rng.choice(PAYMENT_METHODS)
            counter["payment"] += 1
            payments.append({"_id": _oid(rng), "session_id": session["_id"], "parking_id": session["parking_id"],
                             "user_id": session["user_id"], "amount": _d128(total), "method": method, "status": "paid",
                             "idempotency_key": f"seed-payment-{counter['payment']:05d}", "created_at": paid_at})
            session["payment_status"] = "paid"
            event("payment.registered", session["parking_id"], payments[-1]["_id"], session["user_id"], paid_at,
                  {"session_id": str(session["_id"]), "amount": str(total), "method": method})

    def operator_for(owner):
        return manager if rng.random() < 0.2 else owner

    def add_reservation(owner, vehicle, space, starts_at, ends_at, status, created_at, updated_at):
        counter["reservation"] += 1
        tariff = tariff_by[(space["parking_id"], vehicle["vehicle_type"])]
        estimate = reservation_estimate(starts_at, ends_at, tariff["reservation"], tariff["hourly"], tariff["inc"])
        key = f"seed-reservation-{counter['reservation']:05d}"
        reservation = {"_id": _oid(rng), "parking_id": space["parking_id"], "space_id": space["_id"],
                       "user_id": owner["_id"], "vehicle_id": vehicle["_id"], "tariff_id": tariff["_id"],
                       "tariff_snapshot": snapshot(tariff), "estimated_total": _d128(estimate),
                       "starts_at": starts_at, "ends_at": ends_at, "status": status,
                       "idempotency_key": key, "request_fingerprint": _fingerprint(key),
                       "created_at": created_at, "updated_at": updated_at}
        reservations.append(reservation)
        event("reservation.created", space["parking_id"], reservation["_id"], owner["_id"], created_at,
              {"space_id": str(space["_id"]), "starts_at": starts_at.isoformat()})
        if status in ("confirmed", "cancelled", "no_show"):
            event(f"reservation.{status}", space["parking_id"], reservation["_id"], owner["_id"], updated_at, {})
        return reservation

    # 1. History (days -30..-2): walk-in sessions, all completed and paid for most of them.
    for days_ago in range(HISTORY_DAYS, 1, -1):
        day = (now - timedelta(days=days_ago)).replace(hour=0, minute=0)
        for parking in parkings:
            for _ in range(rng.randint(4, 8)):
                vehicle = rng.choice(vehicles)
                entry_at = day + timedelta(hours=UTC_OFFSET_HOURS, minutes=rng.randint(7 * 60, 20 * 60))
                space = pick_space(parking["_id"], vehicle["vehicle_type"], not_before=entry_at)
                if space is None:
                    continue
                duration = rng.randint(25, 300) if vehicle["vehicle_type"] == "carro" else rng.randint(15, 180)
                owner = users_by_id[vehicle["user_id"]]
                session, tariff = open_session(space, vehicle, entry_at, operator_for(owner))
                close_session(session, tariff, entry_at + timedelta(minutes=duration))

    # 2. History reservations: completed (with their session), cancelled and no_show.
    plan = [("completed", 10), ("cancelled", 4), ("no_show", 4)]
    index = 0
    for status, count in plan:
        for _ in range(count):
            owner = usuarios[index % 3] if index < 9 else rng.choice(owners)
            index += 1
            days_ago = rng.randint(3, 29)
            day = (now - timedelta(days=days_ago)).replace(hour=0, minute=0)
            starts_at = day + timedelta(hours=UTC_OFFSET_HOURS, minutes=rng.randint(8 * 60, 19 * 60))
            ends_at = starts_at + timedelta(minutes=rng.choice((60, 120)))
            vehicle = rng.choice(vehicles_by_user[owner["_id"]])
            space = None
            for parking in rng.sample(parkings, len(parkings)):
                space = pick_space(parking["_id"], vehicle["vehicle_type"], not_before=starts_at)
                if space is not None:
                    break
            if space is None:
                continue
            if status == "completed":
                created_at, updated_at = starts_at - timedelta(days=2), ends_at
            elif status == "cancelled":
                created_at = starts_at - timedelta(days=2)
                updated_at = created_at + timedelta(hours=2)
            else:
                created_at = starts_at - timedelta(days=1)
                updated_at = starts_at + timedelta(minutes=settings.RESERVATION_CONFIRM_GRACE_MINUTES)
            reservation = add_reservation(owner, vehicle, space, starts_at, ends_at, status, created_at, updated_at)
            if status == "cancelled":
                reservation.update(cancelled_by=manager["_id"] if counter["reservation"] % 2 == 0 else owner["_id"],
                                   cancelled_at=updated_at,
                                   cancellation_reason=CANCELLATION_REASONS[counter["reservation"] % len(CANCELLATION_REASONS)])
            if status == "no_show":
                reservation["resolved_at"] = updated_at
            if status == "completed":
                session, tariff = open_session(space, vehicle, starts_at + timedelta(minutes=5), owner)
                close_session(session, tariff, ends_at)
                reservation.update(session_id=session["_id"], resolved_at=session["entry_at"])
                event("reservation.completed", space["parking_id"], reservation["_id"], owner["_id"], session["entry_at"],
                      {"session_id": str(session["_id"]), "space_id": str(space["_id"])})

    # 3. Active sessions now: spaces are occupied; long ones trigger the long-session alert.
    used_vehicles = set()
    active_specs = ((5, "carro"), (22, "carro"), (47, "moto"), (75, "carro"), (9 * 60 + 30, "carro"), (12 * 60, "bicicleta"))
    for position, (minutes_ago, kind) in enumerate(active_specs):
        parking = parkings[position % len(parkings)]
        candidates = [v for v in vehicles if v["vehicle_type"] == kind and v["_id"] not in used_vehicles]
        if not candidates:
            continue
        vehicle = rng.choice(candidates)
        space = pick_space(parking["_id"], kind)
        if space is None:
            continue
        used_vehicles.add(vehicle["_id"])
        session, _ = open_session(space, vehicle, now - timedelta(minutes=minutes_ago), operator_for(users_by_id[vehicle["user_id"]]))
        space.update(status="occupied", active_session_id=session["_id"], updated_at=now)
        sessions.append(session)

    # 4. Upcoming reservations: three hold their spaces now (reserved), two are for tomorrow.
    tomorrow = (now + timedelta(days=1)).replace(hour=15, minute=0)
    holds = (
        (usuarios[0], 0, now + timedelta(minutes=5), 60, "pending", now - timedelta(minutes=40), now - timedelta(minutes=40)),
        (usuarios[1], 1, now + timedelta(minutes=8), 60, "pending", now - timedelta(minutes=35), now - timedelta(minutes=35)),
        (usuarios[2], 2, now + timedelta(minutes=10), 120, "confirmed", now - timedelta(minutes=60), now - timedelta(minutes=15)),
        (usuarios[0], 1, tomorrow, 60, "confirmed", now - timedelta(days=1), now - timedelta(days=1)),
        (usuarios[1], 0, tomorrow + timedelta(hours=3), 60, "pending", now - timedelta(hours=3), now - timedelta(hours=3)),
    )
    for position, (owner, parking_index, starts_at, minutes, status, created_at, updated_at) in enumerate(holds):
        parking = parkings[parking_index]
        vehicle = rng.choice([v for v in vehicles_by_user[owner["_id"]] if v["vehicle_type"] == "carro"])
        space = pick_space(parking["_id"], "carro")
        if space is None:
            continue
        held_now = position < 3
        if held_now:
            space["status"] = "reserved"
        reservation = add_reservation(owner, vehicle, space, starts_at, starts_at + timedelta(minutes=minutes),
                                      status, created_at, updated_at)
        if not held_now:
            busy[space["_id"]] = reservation["ends_at"]

    return {"users": users, "vehicles": vehicles, "parkings": parkings, "parking_spaces": spaces,
            "tariffs": tariffs, "reservations": reservations, "parking_sessions": sessions,
            "payments": payments, "parking_events": events}


def print_credentials():
    print("DEMO ACCOUNTS - local demo only, never reuse these passwords outside a local stack:")
    print("  admin    admin@smartpark.com     Admin#2026")
    print("  manager  manager@smartpark.com   Manager#2026")
    print("  user     usuario1@smartpark.com  Usuario#2026  (usuario1..usuario10 share this password)")


async def _connect_redis():
    if not settings.REDIS_ENABLED:
        print("Redis disabled (REDIS_ENABLED=false): alert ZSETs not loaded.")
        return None
    try:
        return await RedisCache.connect()
    except Exception as exc:  # best effort: the app also degrades without Redis
        print(f"WARNING: Redis unavailable ({exc.__class__.__name__}): alert ZSETs not loaded.")
        return None


async def _sync_redis(db, cache):
    reservations = [doc async for doc in db["reservations"].find({"status": "pending"}, {"starts_at": 1, "status": 1})]
    sessions = [doc async for doc in db["parking_sessions"].find({"status": "active"}, {"entry_at": 1, "status": 1})]
    for zset, members in alert_members(reservations, sessions, settings.RESERVATION_CONFIRM_GRACE_MINUTES).items():
        await cache.client.delete(zset)
        if members:
            await cache.client.zadd(zset, members)
    print(f"Redis alerts loaded: {len(reservations)} pending reservations, {len(sessions)} active sessions.")


async def run(force):
    await MongoDB.connect()
    db = MongoDB.get_database()
    cache = await _connect_redis()
    try:
        marker = await db["seed_meta"].find_one({"_id": SEED_ID})
        if marker and not force:
            print(f"Demo data already seeded at {marker['seeded_at']:%Y-%m-%d %H:%M} UTC; nothing changed (use --force to reseed).")
            if cache:
                await _sync_redis(db, cache)
            print_credentials()
            return 0
        if not force and await db["users"].count_documents({}) > 0:
            print("ERROR: the database already has users but no seed marker; refusing to write. Use --force to replace seeded collections.")
            return 1
        if force:
            for name in SEEDED_COLLECTIONS:
                await db[name].drop()
            await MongoDB.create_collections()
        now = datetime.now(timezone.utc)
        hashes = {role: hash_password(password) for role, password in PASSWORDS.items()}
        dataset = build_dataset(now, hashes)
        for name, docs in dataset.items():
            if docs:
                await db[name].insert_many(docs, ordered=False)
        await db["seed_meta"].insert_one({"_id": SEED_ID, "version": SEED_VERSION,
                                          "seeded_at": now.replace(second=0, microsecond=0),
                                          "counts": {name: len(docs) for name, docs in dataset.items()}})
        print("Seed summary (documents per collection):")
        for name, docs in dataset.items():
            print(f"  {name:<18} {len(docs)}")
        statuses = {}
        for session in dataset["parking_sessions"]:
            statuses[session["status"]] = statuses.get(session["status"], 0) + 1
        revenue = sum(p["amount"].to_decimal() for p in dataset["payments"])
        print(f"  sessions by status: {statuses}; paid revenue: {revenue}")
        if cache:
            await _sync_redis(db, cache)
        print_credentials()
        return 0
    finally:
        if cache:
            await cache.close()
        await MongoDB.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="drop the seeded collections and reseed")
    args = parser.parse_args()
    sys.exit(asyncio.run(run(args.force)))


if __name__ == "__main__":
    main()

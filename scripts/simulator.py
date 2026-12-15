#!/usr/bin/env python3
"""SmartPark entries/exits simulator (S20): drives the HTTP API to produce demo data.

Examples:
  python scripts/simulator.py --base-url http://localhost:8000 --email admin@example.com --password <pw> --setup
  python scripts/simulator.py --base-url http://localhost:8000 --email admin@example.com --password <pw> --rate 2 --duration 30 --pay

--email/--password is an admin (or manager) account, used for setup and to read the parking.
The event loop logs in the simulator users created by --setup (sim.userNN@smartpark-sim.com).
Ctrl+C stops the run and still prints the final summary.
"""

import argparse
import math
import random
import sys
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import httpx

API_PREFIX = "/api/v1"
SIM_PASSWORD = "Simulador#2026"
SIM_PARKING_NAME = "Sede Simulador"
SIM_USER_COUNT = 5
SIM_SPACE_COUNT = 20
TARIFFS = (("carro", "Carro hora", "3500.00", "1000.00"), ("moto", "Moto hora", "1500.00", "500.00"))
EVENT_WEIGHTS = {"entry": 0.5, "exit": 0.4, "reservation": 0.1, "payment": 0.2}
PAYMENT_METHODS = ("cash", "card", "transfer")


class SimulatorError(Exception):
    pass


@dataclass
class ActiveSession:
    session_id: str
    token: str
    vehicle_id: str
    entry_at: datetime


@dataclass
class SimUser:
    user_id: str
    token: str
    vehicles: list[dict]


@dataclass
class Summary:
    counts: Counter = field(default_factory=Counter)
    errors: Counter = field(default_factory=Counter)

    def ok(self, kind):
        self.counts[kind] += 1

    def skip(self):
        self.counts["skipped"] += 1

    def error(self, status):
        self.errors[str(status)] += 1

    def line(self):
        parts = [f"{kind}={self.counts[kind]}" for kind in ("entry", "exit", "reservation", "payment", "skipped")]
        by_status = ", ".join(f"{code}={count}" for code, count in sorted(self.errors.items())) or "none"
        return " ".join(parts) + f" errors={sum(self.errors.values())} ({by_status})"


# Pure helpers (no HTTP): covered by tests/test_simulator.py


def schedule_offsets(rate, duration):
    """Seconds from the start at which each event fires."""
    if rate <= 0 or duration <= 0:
        return []
    return [index / rate for index in range(math.floor(rate * duration + 1e-9))]


def choose_event(rng, possible, overdue=False):
    """Pick the next event kind; a session past max stay forces an exit."""
    kinds = sorted(kind for kind in possible if kind in EVENT_WEIGHTS)
    if overdue and "exit" in kinds:
        return "exit"
    if not kinds:
        return None
    return rng.choices(kinds, weights=[EVENT_WEIGHTS[kind] for kind in kinds])[0]


def overdue_sessions(active, now, max_stay_minutes):
    limit = timedelta(minutes=max_stay_minutes)
    return [session for session in active if now - session.entry_at >= limit]


def pick_session_to_exit(rng, active, now, max_stay_minutes):
    """Overdue sessions first; otherwise any active session. Caller guarantees active is not empty."""
    return rng.choice(overdue_sessions(active, now, max_stay_minutes) or active)


def entry_candidates(users, free_spaces, busy_vehicle_ids):
    """(user, vehicle, space) triples where the vehicle is idle and the space accepts its type."""
    return [
        (user, vehicle, space)
        for user in users
        for vehicle in user.vehicles
        if vehicle["id"] not in busy_vehicle_ids
        for space in free_spaces
        if vehicle["vehicle_type"] in space["allowed_vehicle_types"]
    ]


def tariff_for(tariffs, vehicle_type):
    return next((tariff for tariff in tariffs if tariff["vehicle_type"] == vehicle_type), None)


def reservation_window(now, rng):
    starts = now + timedelta(hours=rng.randint(2, 6))
    return starts, starts + timedelta(hours=1)


def parse_time(value):
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def sim_email(index):
    return f"sim.user{index + 1:02d}@smartpark-sim.com"


def new_key():
    return uuid.uuid4().hex


# HTTP layer


class Api:
    def __init__(self, base_url):
        self.http = httpx.Client(base_url=base_url.rstrip("/") + API_PREFIX, timeout=10.0)

    def request(self, method, path, token=None, **kwargs):
        """Response, or None when the server cannot be reached."""
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            return self.http.request(method, path, headers=headers, **kwargs)
        except httpx.HTTPError:
            return None


def status_of(response):
    return response.status_code if response is not None else "network"


def expect(response, what, ok=(200, 201)):
    if response is None or response.status_code not in ok:
        detail = "no response" if response is None else f"{response.status_code} {response.text[:200]}"
        raise SimulatorError(f"{what} failed: {detail}")
    return response.json()


def settle(summary, kind, response, ok=(200, 201)):
    """Record the outcome; return the response when it succeeded, else None."""
    if response is not None and response.status_code in ok:
        summary.ok(kind)
        return response
    summary.error(status_of(response))
    return None


def login(api, email, password):
    response = api.request("POST", "/auth/login", data={"username": email, "password": password})
    if response is None or response.status_code != 200:
        return None
    return response.json()["access_token"]


def ensure_parking(api, admin_token, log):
    parkings = expect(api.request("GET", "/parkings", admin_token), "list parkings")
    for parking in parkings:
        if parking["name"] == SIM_PARKING_NAME:
            log(f"parking: reused {parking['id']}")
            return parking["id"]
    parking = expect(api.request("POST", "/parkings", admin_token, json={
        "name": SIM_PARKING_NAME,
        "address": "Calle 1 # 10-10 demo",
        "city": "Bogota",
        "zones": [
            {"zone_id": "z1", "name": "Zona Norte", "level": 1},
            {"zone_id": "z2", "name": "Zona Sur", "level": 2},
        ],
    }), "create parking")
    log(f"parking: created {parking['id']}")
    return parking["id"]


def ensure_spaces(api, admin_token, parking_id, log):
    existing = expect(api.request("GET", f"/parkings/{parking_id}/spaces", admin_token), "list spaces")
    if existing:
        log(f"spaces: reused {len(existing)}")
        return
    for number in range(SIM_SPACE_COUNT):
        expect(api.request("POST", f"/parkings/{parking_id}/spaces", admin_token, json={
            "zone_id": "z1" if number % 2 == 0 else "z2",
            "space_code": f"SIM-{number + 1:03d}",
            "allowed_vehicle_types": ["carro", "moto"] if number % 4 == 0 else ["carro"],
            "status": "available",
        }), "create space")
    log(f"spaces: created {SIM_SPACE_COUNT}")


def ensure_tariffs(api, admin_token, parking_id, log):
    existing = expect(api.request("GET", f"/parkings/{parking_id}/tariffs", admin_token), "list tariffs")
    have = {tariff["vehicle_type"] for tariff in existing}
    for vehicle_type, name, hourly_rate, reservation_rate in TARIFFS:
        if vehicle_type in have:
            continue
        expect(api.request("POST", f"/parkings/{parking_id}/tariffs", admin_token, json={
            "parking_id": parking_id,
            "name": name,
            "vehicle_type": vehicle_type,
            "hourly_rate": hourly_rate,
            "reservation_rate": reservation_rate,
        }), "create tariff")
        log(f"tariff: created {vehicle_type}")


def ensure_users(api, admin_token, log):
    for index in range(SIM_USER_COUNT):
        email = sim_email(index)
        created = api.request("POST", "/users", json={
            "full_name": f"Usuario Simulador {index + 1:02d}",
            "email": email,
            "phone": f"+57 300 500 {index:04d}",
            "password": SIM_PASSWORD,
        })
        if created is not None and created.status_code == 201:
            log(f"user: created {email}")
        user = expect(api.request("GET", f"/users/by-email/{email}", admin_token), "find user")
        vehicles = expect(api.request("GET", f"/vehicles/user/{user['id']}", admin_token), "list vehicles")
        if vehicles:
            continue
        plates = [("carro", f"SIM{index:03d}C")] + ([("moto", f"SIM{index:03d}M")] if index % 2 == 0 else [])
        for vehicle_type, plate in plates:
            expect(api.request("POST", "/vehicles", admin_token, json={
                "plate": plate, "vehicle_type": vehicle_type, "user_id": user["id"],
            }), "create vehicle")
        log(f"vehicles: created {len(plates)} for {email}")


def setup_demo(api, admin_token, parking_id, log):
    if parking_id is None:
        parking_id = ensure_parking(api, admin_token, log)
    ensure_spaces(api, admin_token, parking_id, log)
    ensure_tariffs(api, admin_token, parking_id, log)
    ensure_users(api, admin_token, log)
    return parking_id


def find_parking_id(api, admin_token):
    parkings = expect(api.request("GET", "/parkings", admin_token), "list parkings")
    match = next((p for p in parkings if p["name"] == SIM_PARKING_NAME), None) or (parkings[0] if parkings else None)
    if match is None:
        raise SimulatorError("no parkings found; run once with --setup")
    return match["id"]


def load_simulator_state(api, admin_token, parking_id):
    users, active = [], []
    for index in range(SIM_USER_COUNT):
        token = login(api, sim_email(index), SIM_PASSWORD)
        if token is None:
            continue
        user_id = expect(api.request("GET", "/auth/me", token), "read profile")["id"]
        vehicles = expect(api.request("GET", f"/vehicles/user/{user_id}", token), "list vehicles")
        users.append(SimUser(user_id, token, vehicles))
        sessions = expect(api.request("GET", "/sessions", token, params={"parking_id": parking_id, "status": "active"}), "list sessions")
        active += [ActiveSession(s["id"], token, s["vehicle_id"], parse_time(s["entry_at"])) for s in sessions]
    if not users:
        raise SimulatorError("no simulator users can log in; run once with --setup")
    tariffs = expect(api.request("GET", f"/parkings/{parking_id}/tariffs", admin_token, params={"active": "true"}), "list tariffs")
    return users, active, tariffs


# Event execution


@dataclass
class Run:
    api: Api
    admin_token: str
    parking_id: str
    tariffs: list[dict]
    users: list[SimUser]
    active: list[ActiveSession]
    unpaid: list[tuple[str, str]]
    rng: random.Random
    summary: Summary
    max_stay: int
    reservations: bool
    pay: bool


def free_spaces(run):
    response = run.api.request("GET", f"/parkings/{run.parking_id}/spaces", run.admin_token, params={"status": "available"})
    if response is None or response.status_code != 200:
        run.summary.error(status_of(response))
        return None
    return response.json()


def do_entry(run, now, pairs):
    user, vehicle, space = run.rng.choice(pairs)
    tariff = tariff_for(run.tariffs, vehicle["vehicle_type"])
    if tariff is None:
        return run.summary.skip()
    response = settle(run.summary, "entry", run.api.request("POST", "/sessions/entry", user.token, json={
        "parking_id": run.parking_id,
        "space_id": space["id"],
        "vehicle_id": vehicle["id"],
        "tariff_id": tariff["id"],
        "idempotency_key": new_key(),
    }), ok=(201,))
    if response is not None:
        data = response.json()
        run.active.append(ActiveSession(data["id"], user.token, vehicle["id"], parse_time(data["entry_at"])))


def do_exit(run, now, pairs):
    session = pick_session_to_exit(run.rng, run.active, now, run.max_stay)
    response = run.api.request("POST", f"/sessions/{session.session_id}/exit", session.token)
    if response is not None:
        run.active.remove(session)  # closed now, or already closed on the server
    if settle(run.summary, "exit", response) is not None and run.pay:
        run.unpaid.append((session.session_id, session.token))


def do_reservation(run, now, pairs):
    user, vehicle, space = run.rng.choice(pairs)
    tariff = tariff_for(run.tariffs, vehicle["vehicle_type"])
    if tariff is None:
        return run.summary.skip()
    starts, ends = reservation_window(now, run.rng)
    settle(run.summary, "reservation", run.api.request("POST", "/reservations", user.token, json={
        "space_id": space["id"],
        "vehicle_id": vehicle["id"],
        "tariff_id": tariff["id"],
        "starts_at": starts.isoformat(),
        "ends_at": ends.isoformat(),
        "idempotency_key": new_key(),
    }), ok=(201,))


def do_payment(run, now, pairs):
    session_id, token = run.rng.choice(run.unpaid)
    response = run.api.request("POST", f"/sessions/{session_id}/payments", token, json={
        "method": run.rng.choice(PAYMENT_METHODS),
        "idempotency_key": new_key(),
    })
    if response is not None:
        run.unpaid.remove((session_id, token))  # paid, or refused for good (409/501)
    settle(run.summary, "payment", response, ok=(201,))


HANDLERS = {"entry": do_entry, "exit": do_exit, "reservation": do_reservation, "payment": do_payment}


def step(run, now):
    spaces = free_spaces(run)
    if spaces is None:
        return
    pairs = entry_candidates(run.users, spaces, {s.vehicle_id for s in run.active})
    possible = set()
    if pairs:
        possible.add("entry")
        if run.reservations:
            possible.add("reservation")
    if run.active:
        possible.add("exit")
    if run.pay and run.unpaid:
        possible.add("payment")
    overdue = bool(overdue_sessions(run.active, now, run.max_stay))
    kind = choose_event(run.rng, possible, overdue=overdue)
    if kind is None:
        return run.summary.skip()
    HANDLERS[kind](run, now, pairs)


def run_loop(run, rate, duration, log):
    started = time.monotonic()
    for index, offset in enumerate(schedule_offsets(rate, duration)):
        wait = started + offset - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        step(run, datetime.now(timezone.utc))
        if (index + 1) % 10 == 0:
            log(f"[{time.monotonic() - started:6.1f}s] {run.summary.line()}")


def parse_args(argv):
    parser = argparse.ArgumentParser(description="SmartPark entries/exits simulator")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--email", required=True, help="admin or manager account")
    parser.add_argument("--password", required=True)
    parser.add_argument("--parking-id", help="defaults to the simulator parking (or the first parking)")
    parser.add_argument("--rate", type=float, default=2.0, help="events per second")
    parser.add_argument("--duration", type=float, default=300.0, help="seconds")
    parser.add_argument("--max-stay-minutes", type=int, default=120)
    parser.add_argument("--reservations", action="store_true", help="also create reservations")
    parser.add_argument("--pay", action="store_true", help="also pay closed sessions")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--setup", action="store_true", help="create missing demo data first")
    return parser.parse_args(argv)


def run_cli(args, api, log=print):
    admin_token = login(api, args.email, args.password)
    if admin_token is None:
        raise SimulatorError("login failed for --email/--password")
    if args.setup:
        setup_demo(api, admin_token, args.parking_id, log)
    parking_id = args.parking_id or find_parking_id(api, admin_token)
    users, active, tariffs = load_simulator_state(api, admin_token, parking_id)
    log(f"simulating parking {parking_id}: {len(users)} users, {len(active)} open sessions, "
        f"rate {args.rate}/s for {args.duration:g}s, seed {args.seed}")
    run = Run(api, admin_token, parking_id, tariffs, users, active, [], random.Random(args.seed),
              Summary(), args.max_stay_minutes, args.reservations, args.pay)
    try:
        run_loop(run, args.rate, args.duration, log)
    except KeyboardInterrupt:
        log("interrupted")
    log(f"final: {run.summary.line()}")
    return 0


def main(argv=None):
    args = parse_args(argv)
    try:
        return run_cli(args, Api(args.base_url))
    except SimulatorError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

import asyncio
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import seed_mongo  # noqa: E402
from app.database.redis_cache import ALERT_RESERVATIONS_ZSET, ALERT_SESSIONS_ZSET  # noqa: E402
from app.services.parkingsessionservice.parking_session_service_impl import ParkingSessionServiceImpl  # noqa: E402

NOW = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)
GRACE = 15


HASHES = {"admin": "hash-admin", "manager": "hash-manager", "user": "hash-user"}


def dataset(now=NOW):
    return seed_mongo.build_dataset(now, HASHES)


def test_fixed_demo_accounts_exist_with_roles_and_names():
    users = {u["email"]: u for u in dataset()["users"]}
    expected = {
        "admin@smartpark.com": ("admin", "Administrador SmartPark"),
        "manager@smartpark.com": ("manager", "Gerente de Sede"),
        "usuario1@smartpark.com": ("user", "Laura Gómez"),
        "usuario2@smartpark.com": ("user", "Carlos Pérez"),
        "usuario3@smartpark.com": ("user", "Valentina Ríos"),
    }
    for email, (role, name) in expected.items():
        assert users[email]["role"] == role
        assert users[email]["full_name"] == name
    assert users["admin@smartpark.com"]["password_hash"] == HASHES["admin"]
    assert users["manager@smartpark.com"]["password_hash"] == HASHES["manager"]
    assert users["usuario1@smartpark.com"]["password_hash"] == HASHES["user"]


def test_demo_users_1_to_3_have_vehicles_sessions_reservations_and_payments():
    data = dataset()
    for email in ("usuario1@smartpark.com", "usuario2@smartpark.com", "usuario3@smartpark.com"):
        user_id = next(u["_id"] for u in data["users"] if u["email"] == email)
        assert any(v["user_id"] == user_id for v in data["vehicles"])
        sessions = [s for s in data["parking_sessions"] if s["user_id"] == user_id]
        assert sessions
        assert any(r["user_id"] == user_id for r in data["reservations"])
        session_ids = {s["_id"] for s in sessions}
        assert any(p["session_id"] in session_ids for p in data["payments"])


def test_dataset_is_deterministic_for_the_same_clock():
    assert dataset() == dataset()


def test_three_parkings_with_realistic_space_counts():
    data = dataset()
    assert len(data["parkings"]) == 3
    counts = Counter(space["parking_id"] for space in data["parking_spaces"])
    assert len(counts) == 3
    assert all(20 <= count <= 40 for count in counts.values())


def test_unique_keys_have_no_duplicates():
    data = dataset()

    def duplicates(collection, fields, partial=None):
        docs = [doc for doc in data[collection] if partial is None or partial(doc)]
        seen = Counter(tuple(doc.get(field) for field in fields) for doc in docs)
        return [key for key, count in seen.items() if count > 1]

    assert duplicates("users", ("email",)) == []
    assert duplicates("vehicles", ("plate",), partial=lambda doc: "plate" in doc) == []
    assert duplicates("parking_spaces", ("parking_id", "space_code")) == []
    assert duplicates("parking_sessions", ("created_by", "idempotency_key")) == []
    assert duplicates("parking_sessions", ("space_id",), partial=lambda d: d["status"] == "active") == []
    assert duplicates("parking_sessions", ("vehicle_id",), partial=lambda d: d["status"] == "active") == []
    assert duplicates("reservations", ("user_id", "idempotency_key")) == []
    assert duplicates("payments", ("idempotency_key",)) == []
    assert duplicates("payments", ("session_id",)) == []


def test_statuses_and_roles_cover_the_domain():
    data = dataset()
    assert {r["status"] for r in data["reservations"]} == {"pending", "confirmed", "cancelled", "no_show", "completed"}
    assert {s["status"] for s in data["parking_sessions"]} == {"active", "completed"}
    assert {s["status"] for s in data["parking_spaces"]} == {"available", "occupied", "reserved", "out_of_service"}
    assert {u["role"] for u in data["users"]} == {"admin", "manager", "user"}


def test_active_sessions_occupy_their_spaces():
    data = dataset()
    spaces = {space["_id"]: space for space in data["parking_spaces"]}
    active = [s for s in data["parking_sessions"] if s["status"] == "active"]
    assert active
    for session in active:
        assert spaces[session["space_id"]]["status"] == "occupied"
        assert spaces[session["space_id"]]["active_session_id"] == session["_id"]
    assert sum(space["status"] == "occupied" for space in spaces.values()) == len(active)


def test_upcoming_holds_mark_their_spaces_reserved():
    data = dataset()
    spaces = {space["_id"]: space for space in data["parking_spaces"]}
    holds = [
        r for r in data["reservations"]
        if r["status"] in {"pending", "confirmed"} and r["starts_at"] <= NOW + timedelta(minutes=15) and r["ends_at"] > NOW
    ]
    assert holds
    for hold in holds:
        assert spaces[hold["space_id"]]["status"] == "reserved"
    assert sum(space["status"] == "reserved" for space in spaces.values()) == len(holds)


def test_completed_sessions_bill_with_the_app_rule():
    data = dataset()
    completed = [s for s in data["parking_sessions"] if s["status"] == "completed"]
    assert completed
    for session in completed:
        snapshot = session["tariff_snapshot"]
        duration, total = seed_mongo.billing_for(
            session["entry_at"], session["exit_at"], snapshot["hourly_rate"].to_decimal(),
            snapshot["billing_increment_minutes"],
        )
        assert duration == session["duration_minutes"]
        assert total == session["total_amount"].to_decimal()


def test_billing_helper_matches_the_service_exit_rule():
    class FakeSessions:
        def __init__(self, session):
            self.session = session
            self.closed = None

        async def find_by_id(self, _session_id):
            return self.session

        async def close_active(self, session_id, exit_at, duration, total):
            self.closed = (exit_at, duration, total)
            return {"id": session_id}

    for minutes in (0, 1, 59, 60, 61, 95, 241):
        entry = datetime.now(timezone.utc) - timedelta(minutes=minutes, seconds=7)
        repo = FakeSessions({
            "id": "s1", "user_id": "u1", "parking_id": "p1", "status": "active", "entry_at": entry,
            "tariff_snapshot": {"hourly_rate": Decimal("3500.00"), "billing_increment_minutes": 60},
        })
        service = ParkingSessionServiceImpl(None, None, None, repo)
        asyncio.run(service.exit("s1", {"id": "u1", "role": "user"}))
        exit_at, duration, total = repo.closed
        assert seed_mongo.billing_for(entry, exit_at, Decimal("3500.00"), 60) == (duration, total)


def test_payments_follow_completed_sessions():
    data = dataset()
    sessions = {s["_id"]: s for s in data["parking_sessions"]}
    payments = data["payments"]
    completed = [s for s in sessions.values() if s["status"] == "completed"]
    assert len(payments) >= 0.8 * len(completed)
    for payment in payments:
        session = sessions[payment["session_id"]]
        assert session["status"] == "completed"
        assert session["payment_status"] == "paid"
        assert payment["amount"].to_decimal() == session["total_amount"].to_decimal()


def test_events_match_the_seeded_operations():
    data = dataset()
    kinds = Counter(event["type"] for event in data["parking_events"])
    sessions = data["parking_sessions"]
    assert kinds["session.entry"] == len(sessions)
    assert kinds["session.exit"] == sum(s["status"] == "completed" for s in sessions)
    assert kinds["payment.registered"] == len(data["payments"])


def test_redis_alert_members_use_the_app_scores():
    data = dataset()
    members = seed_mongo.alert_members(data["reservations"], data["parking_sessions"], GRACE)
    pending = [r for r in data["reservations"] if r["status"] == "pending"]
    active = [s for s in data["parking_sessions"] if s["status"] == "active"]
    assert members[ALERT_RESERVATIONS_ZSET] == {
        str(r["_id"]): (r["starts_at"] + timedelta(minutes=GRACE)).timestamp() for r in pending
    }
    assert members[ALERT_SESSIONS_ZSET] == {str(s["_id"]): s["entry_at"].timestamp() for s in active}


def test_seed_uses_no_show_and_stores_cancellation_and_resolution_fields():
    data = dataset()
    cancelled = [r for r in data["reservations"] if r["status"] == "cancelled"]
    assert cancelled and all(r["cancelled_by"] and r["cancelled_at"] and r["cancellation_reason"] for r in cancelled)
    no_shows = [r for r in data["reservations"] if r["status"] == "no_show"]
    assert no_shows and all(r["resolved_at"] for r in no_shows)
    completed = [r for r in data["reservations"] if r["status"] == "completed"]
    assert completed and all(r["session_id"] and r["resolved_at"] for r in completed)

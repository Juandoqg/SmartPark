from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.schemas.payment_schema import PaymentCreate
from app.services.eventservice.event_recorder import record_event
from app.services.parkingsessionservice.parking_session_service_impl import ParkingSessionServiceImpl
from app.services.paymentservice.payment_service_impl import PaymentServiceImpl
from app.services.reservationservice.reservation_service_impl import ReservationServiceImpl

USER = {"id": "u1", "role": "user"}
STARTS_AT = datetime.now(timezone.utc) + timedelta(hours=2)
ENDS_AT = STARTS_AT + timedelta(hours=1)
ENTRY = {
    "parking_id": "p1", "space_id": "s1", "vehicle_id": "v1", "tariff_id": "t1",
    "idempotency_key": "key-12345",
}


def recorded(event_repository):
    """The single event dict passed to EventRepository.record."""
    return event_repository.record.await_args.args[0]


def session_service(event_repository=None):
    spaces = AsyncMock()
    spaces.find_by_id.return_value = {"parking_id": "p1", "allowed_vehicle_types": ["car"], "status": "available"}
    vehicles = AsyncMock()
    vehicles.find_by_id.return_value = {"user_id": "u1", "vehicle_type": "car"}
    tariffs = AsyncMock()
    tariffs.find_by_id.return_value = {
        "parking_id": "p1", "vehicle_type": "car", "active": True, "name": "std", "currency": "COP",
        "hourly_rate": "1000", "reservation_rate": "800", "billing_increment_minutes": 60,
    }
    sessions = AsyncMock()
    sessions.find_by_idempotency_key.return_value = None
    sessions.find_active_by_vehicle.return_value = None
    sessions.create_active.return_value = {"id": "ses1", "parking_id": "p1", "entry_at": datetime.now(timezone.utc)}
    sessions.find_by_id.return_value = {
        "id": "ses1", "status": "active", "user_id": "u1", "parking_id": "p1",
        "entry_at": datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc),
        "tariff_snapshot": {"hourly_rate": "1000", "billing_increment_minutes": 60},
    }
    sessions.close_active.return_value = {"id": "ses1", "status": "completed"}
    return ParkingSessionServiceImpl(spaces, vehicles, tariffs, sessions, event_repository=event_repository)


def reservation_service(event_repository=None):
    spaces = AsyncMock()
    spaces.find_by_id.return_value = {"parking_id": "p1", "status": "available", "allowed_vehicle_types": ["carro"]}
    vehicles = AsyncMock()
    vehicles.find_by_id.return_value = {"user_id": "u1", "vehicle_type": "carro"}
    tariffs = AsyncMock()
    tariffs.find_by_id.return_value = {
        "parking_id": "p1", "vehicle_type": "carro", "active": True, "name": "Base", "currency": "COP",
        "hourly_rate": 1000, "reservation_rate": 0, "billing_increment_minutes": 60,
    }
    reservations = AsyncMock()
    reservations.find_by_idempotency_key.return_value = None
    reservations.has_overlap.return_value = False
    reservations.resolve_no_shows.return_value = []
    reservations.create.side_effect = lambda data: {"id": "r1", **data}
    reservations.confirm.return_value = {"id": "r1", "parking_id": "p1", "status": "confirmed"}
    reservations.cancel.return_value = {"id": "r1", "parking_id": "p1", "status": "cancelled"}
    return ReservationServiceImpl(spaces, vehicles, tariffs, reservations, event_repository=event_repository), reservations


def create_data():
    return SimpleNamespace(
        space_id="s1", vehicle_id="v1", tariff_id="t1", starts_at=STARTS_AT, ends_at=ENDS_AT,
        idempotency_key="idem-12345678",
        model_dump=lambda: {
            "space_id": "s1", "vehicle_id": "v1", "tariff_id": "t1", "starts_at": STARTS_AT,
            "ends_at": ENDS_AT, "idempotency_key": "idem-12345678",
        },
    )


def payment_service(event_repository=None):
    session = {
        "id": "s1", "parking_id": "p1", "user_id": "u1", "status": "completed",
        "payment_status": "pending", "total_amount": Decimal("15000.00"),
    }
    sessions = AsyncMock()
    sessions.find_by_id.return_value = session
    payments = AsyncMock()
    payments.find_by_idempotency_key.return_value = None
    payments.create.side_effect = lambda data: {"id": "pay1", **data}
    return PaymentServiceImpl(sessions, payments, event_repository=event_repository)


PAYMENT_DATA = PaymentCreate(method="cash", idempotency_key="pay-key-0001")


# --- best-effort recorder -------------------------------------------------

@pytest.mark.asyncio
async def test_record_event_without_repository_records_nothing():
    await record_event(None, "session.entry", "p1", "ses1", "u1", {"space_id": "s1"})


@pytest.mark.asyncio
async def test_record_event_swallows_repository_failures():
    repository = AsyncMock()
    repository.record.side_effect = RuntimeError("mongo down")

    await record_event(repository, "session.entry", "p1", "ses1", "u1")

    repository.record.assert_awaited_once()


@pytest.mark.asyncio
async def test_record_event_builds_event_with_string_ids_and_utc_time():
    repository = AsyncMock()

    await record_event(repository, "payment.registered", "p1", "pay1", "u1", {"amount": "10"})

    event = recorded(repository)
    assert event["type"] == "payment.registered"
    assert (event["parking_id"], event["entity_id"], event["user_id"]) == ("p1", "pay1", "u1")
    assert event["payload"] == {"amount": "10"}
    assert event["created_at"].tzinfo is not None


# --- service hooks --------------------------------------------------------

@pytest.mark.asyncio
async def test_session_entry_records_session_entry_event():
    events = AsyncMock()
    service = session_service(events)

    session = await service.entry(SimpleNamespace(model_dump=lambda: dict(ENTRY), **ENTRY), USER)

    event = recorded(events)
    assert event["type"] == "session.entry"
    assert (event["parking_id"], event["entity_id"], event["user_id"]) == ("p1", session["id"], "u1")
    assert event["payload"] == {"space_id": "s1", "vehicle_id": "v1"}


@pytest.mark.asyncio
async def test_session_exit_records_session_exit_event_with_duration_and_total():
    events = AsyncMock()
    service = session_service(events)

    await service.exit("ses1", USER)

    event = recorded(events)
    assert event["type"] == "session.exit"
    assert (event["parking_id"], event["entity_id"], event["user_id"]) == ("p1", "ses1", "u1")
    assert isinstance(event["payload"]["duration_minutes"], int)
    assert isinstance(event["payload"]["total_amount"], str)


@pytest.mark.asyncio
async def test_reservation_create_records_reservation_created_event():
    events = AsyncMock()
    service, _ = reservation_service(events)

    reservation = await service.create(create_data(), USER)

    event = recorded(events)
    assert event["type"] == "reservation.created"
    assert (event["parking_id"], event["entity_id"], event["user_id"]) == ("p1", reservation["id"], "u1")
    assert event["payload"]["space_id"] == "s1"


@pytest.mark.asyncio
async def test_reservation_confirm_records_reservation_confirmed_event():
    events = AsyncMock()
    service, _ = reservation_service(events)

    await service.confirm("r1", USER)

    event = recorded(events)
    assert event["type"] == "reservation.confirmed"
    assert (event["parking_id"], event["entity_id"], event["user_id"]) == ("p1", "r1", "u1")


@pytest.mark.asyncio
async def test_reservation_cancel_records_reservation_cancelled_event():
    events = AsyncMock()
    service, _ = reservation_service(events)

    await service.cancel("r1", USER, "Cambio de planes")

    event = recorded(events)
    assert event["type"] == "reservation.cancelled"
    assert (event["parking_id"], event["entity_id"], event["user_id"]) == ("p1", "r1", "u1")


@pytest.mark.asyncio
async def test_reservation_no_show_records_one_event_per_resolved_id():
    events = AsyncMock()
    service, reservations = reservation_service(events)
    reservations.resolve_no_shows.return_value = [
        {"id": "r1", "parking_id": "p1", "user_id": "u1"},
        {"id": "r2", "parking_id": "p2", "user_id": "u2"},
    ]

    await service.resolve_no_shows()

    assert events.record.await_count == 2
    first, second = (call.args[0] for call in events.record.await_args_list)
    assert (first["type"], first["entity_id"], first["parking_id"], first["user_id"]) == (
        "reservation.no_show", "r1", "p1", "u1")
    assert (second["type"], second["entity_id"], second["parking_id"], second["user_id"]) == (
        "reservation.no_show", "r2", "p2", "u2")


@pytest.mark.asyncio
async def test_payment_register_records_payment_registered_event():
    events = AsyncMock()
    service = payment_service(events)

    payment = await service.register("s1", PAYMENT_DATA, USER)

    event = recorded(events)
    assert event["type"] == "payment.registered"
    assert (event["parking_id"], event["entity_id"], event["user_id"]) == ("p1", payment["id"], "u1")
    assert event["payload"] == {"session_id": "s1", "amount": "15000.00", "method": "cash"}


@pytest.mark.asyncio
async def test_failing_event_repository_does_not_break_payment_register():
    events = AsyncMock()
    events.record.side_effect = RuntimeError("mongo down")
    service = payment_service(events)

    payment = await service.register("s1", PAYMENT_DATA, USER)

    assert payment["status"] == "paid"


@pytest.mark.asyncio
async def test_failing_event_repository_does_not_break_session_entry():
    events = AsyncMock()
    events.record.side_effect = RuntimeError("mongo down")
    service = session_service(events)

    session = await service.entry(SimpleNamespace(model_dump=lambda: dict(ENTRY), **ENTRY), USER)

    assert session["id"] == "ses1"


@pytest.mark.asyncio
async def test_services_without_event_repository_keep_working_and_record_nothing():
    service, _ = reservation_service()
    reservation = await service.create(create_data(), USER)
    payment = await payment_service().register("s1", PAYMENT_DATA, USER)

    assert reservation["status"] == "pending"
    assert payment["status"] == "paid"

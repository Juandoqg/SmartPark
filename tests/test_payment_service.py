from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from app.repositories.ports import RepositoryConflictError
from app.services.paymentservice.payment_errors import PaymentError
from app.services.paymentservice.payment_service_impl import PaymentServiceImpl
from app.schemas.payment_schema import PaymentCreate

USER = {"id": "u1", "role": "user"}
PAYMENT_DATA = PaymentCreate(method="cash", idempotency_key="pay-key-0001")


def closed_session(**overrides):
    session = {
        "id": "s1", "parking_id": "p1", "user_id": "u1", "status": "completed",
        "payment_status": "pending", "total_amount": Decimal("15000.00"),
    }
    session.update(overrides)
    return session


def build_service(session, cache=None):
    sessions = AsyncMock()
    sessions.find_by_id.return_value = session
    payments = AsyncMock()
    payments.create.side_effect = lambda data: {"id": "pay1", **data}
    payments.find_by_idempotency_key.return_value = None
    return PaymentServiceImpl(sessions, payments, cache=cache), sessions, payments


def stored_payment(**overrides):
    payment = {"id": "pay0", "session_id": "s1", "parking_id": "p1", "user_id": "u1", "amount": Decimal("15000.00"),
               "method": "cash", "status": "paid", "idempotency_key": "pay-key-0001"}
    payment.update(overrides)
    return payment


@pytest.mark.asyncio
async def test_retry_with_same_key_and_session_returns_original_payment_without_charging_again():
    service, sessions, payments = build_service(closed_session(payment_status="paid"))
    payments.find_by_idempotency_key.return_value = stored_payment()

    payment, replayed = await service.register_or_replay("s1", PAYMENT_DATA, USER)

    assert replayed is True
    assert payment["id"] == "pay0"
    payments.find_by_idempotency_key.assert_awaited_once_with("pay-key-0001")
    payments.create.assert_not_awaited()
    sessions.mark_paid.assert_not_awaited()


@pytest.mark.asyncio
async def test_retry_with_redis_key_already_claimed_returns_stored_payment_instead_of_409():
    cache = AsyncMock()
    cache.acquire_idempotency_key.return_value = False
    service, sessions, payments = build_service(closed_session(payment_status="paid"), cache=cache)
    payments.find_by_idempotency_key.return_value = stored_payment()

    payment, replayed = await service.register_or_replay("s1", PAYMENT_DATA, USER)

    assert replayed is True
    assert payment["id"] == "pay0"
    payments.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_same_key_for_another_session_is_409():
    service, sessions, payments = build_service(closed_session())
    payments.find_by_idempotency_key.return_value = stored_payment(session_id="other-session")

    with pytest.raises(PaymentError) as error:
        await service.register_or_replay("s1", PAYMENT_DATA, USER)

    assert error.value.status_code == 409
    payments.create.assert_not_awaited()
    sessions.mark_paid.assert_not_awaited()


@pytest.mark.asyncio
async def test_new_payment_is_not_flagged_as_replay():
    service, sessions, payments = build_service(closed_session())

    payment, replayed = await service.register_or_replay("s1", PAYMENT_DATA, USER)

    assert replayed is False
    assert payment["status"] == "paid"


@pytest.mark.asyncio
async def test_replay_does_not_record_a_second_event():
    event_repository = AsyncMock()
    sessions = AsyncMock()
    sessions.find_by_id.return_value = closed_session(payment_status="paid")
    payments = AsyncMock()
    payments.find_by_idempotency_key.return_value = stored_payment()
    service = PaymentServiceImpl(sessions, payments, event_repository=event_repository)

    await service.register_or_replay("s1", PAYMENT_DATA, USER)

    event_repository.record.assert_not_awaited()


@pytest.mark.asyncio
async def test_register_creates_paid_payment_for_session_total_and_marks_session_paid():
    service, sessions, payments = build_service(closed_session())

    result = await service.register("s1", PAYMENT_DATA, USER)

    assert result["amount"] == Decimal("15000.00")
    assert result["status"] == "paid"
    payload = payments.create.await_args.args[0]
    assert payload["session_id"] == "s1"
    assert payload["parking_id"] == "p1"
    assert payload["user_id"] == "u1"
    assert payload["amount"] == Decimal("15000.00")
    assert payload["method"] == "cash"
    assert payload["status"] == "paid"
    assert payload["idempotency_key"] == "pay-key-0001"
    sessions.mark_paid.assert_awaited_once_with("s1")


@pytest.mark.asyncio
async def test_register_unknown_session_is_404():
    service, sessions, payments = build_service(None)

    with pytest.raises(PaymentError) as error:
        await service.register("missing", PAYMENT_DATA, USER)

    assert error.value.status_code == 404
    payments.create.assert_not_awaited()
    sessions.mark_paid.assert_not_awaited()


@pytest.mark.asyncio
async def test_register_active_session_is_409():
    service, sessions, payments = build_service(closed_session(status="active", exit_at=None))

    with pytest.raises(PaymentError) as error:
        await service.register("s1", PAYMENT_DATA, USER)

    assert error.value.status_code == 409
    payments.create.assert_not_awaited()
    sessions.mark_paid.assert_not_awaited()


@pytest.mark.asyncio
async def test_register_already_paid_session_is_409():
    service, sessions, payments = build_service(closed_session(payment_status="paid"))

    with pytest.raises(PaymentError) as error:
        await service.register("s1", PAYMENT_DATA, USER)

    assert error.value.status_code == 409
    payments.create.assert_not_awaited()
    sessions.mark_paid.assert_not_awaited()


@pytest.mark.asyncio
async def test_register_duplicate_idempotency_key_is_409():
    cache = AsyncMock()
    cache.acquire_idempotency_key.return_value = False
    service, sessions, payments = build_service(closed_session(), cache=cache)

    with pytest.raises(PaymentError) as error:
        await service.register("s1", PAYMENT_DATA, USER)

    assert error.value.status_code == 409
    cache.acquire_idempotency_key.assert_awaited_once()
    assert cache.acquire_idempotency_key.await_args.args[0] == "payment:pay-key-0001"
    payments.create.assert_not_awaited()
    sessions.mark_paid.assert_not_awaited()


@pytest.mark.asyncio
async def test_register_new_idempotency_key_with_cache_registers_payment():
    cache = AsyncMock()
    cache.acquire_idempotency_key.return_value = True
    service, sessions, payments = build_service(closed_session(), cache=cache)

    result = await service.register("s1", PAYMENT_DATA, USER)

    assert result["status"] == "paid"
    payments.create.assert_awaited_once()
    sessions.mark_paid.assert_awaited_once_with("s1")


@pytest.mark.asyncio
async def test_register_works_without_cache():
    service, sessions, payments = build_service(closed_session(), cache=None)

    result = await service.register("s1", PAYMENT_DATA, USER)

    assert result["amount"] == Decimal("15000.00")
    sessions.mark_paid.assert_awaited_once_with("s1")


@pytest.mark.asyncio
async def test_register_duplicate_payment_in_repository_is_409():
    service, sessions, payments = build_service(closed_session())
    payments.create.side_effect = RepositoryConflictError("duplicate")

    with pytest.raises(PaymentError) as error:
        await service.register("s1", PAYMENT_DATA, USER)

    assert error.value.status_code == 409
    sessions.mark_paid.assert_not_awaited()


@pytest.mark.asyncio
async def test_register_by_other_user_is_403():
    service, sessions, payments = build_service(closed_session(user_id="someone-else"))

    with pytest.raises(PaymentError) as error:
        await service.register("s1", PAYMENT_DATA, USER)

    assert error.value.status_code == 403
    payments.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_register_without_payment_repository_is_501():
    sessions = AsyncMock()
    service = PaymentServiceImpl(sessions, None)

    with pytest.raises(PaymentError) as error:
        await service.register("s1", PAYMENT_DATA, USER)

    assert error.value.status_code == 501
    sessions.find_by_id.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_for_session_returns_payments_of_session():
    service, sessions, payments = build_service(closed_session())
    payments.find_by_session.return_value = [{"id": "pay1", "amount": Decimal("15000.00")}]

    result = await service.list_for_session("s1", USER)

    assert result == [{"id": "pay1", "amount": Decimal("15000.00")}]
    payments.find_by_session.assert_awaited_once_with("s1")


@pytest.mark.asyncio
async def test_list_for_session_unknown_session_is_404():
    service, sessions, payments = build_service(None)

    with pytest.raises(PaymentError) as error:
        await service.list_for_session("missing", USER)

    assert error.value.status_code == 404
    payments.find_by_session.assert_not_awaited()

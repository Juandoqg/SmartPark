import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from math import ceil

from app.config.settings import settings
from app.database.redis_cache import ALERT_RESERVATIONS_ZSET, ALERT_SESSIONS_ZSET
from app.repositories.ports import RepositoryConflictError
from app.services.eventservice.event_recorder import record_event
from app.services.parkingspaceservice.reserved_spaces import sync_reserved_spaces
from app.services.parkingsessionservice.parking_session_errors import ParkingSessionError
from app.services.parkingsessionservice.parking_session_service import ParkingSessionService


class ParkingSessionServiceImpl(ParkingSessionService):
    def __init__(self, space_repository, vehicle_repository, tariff_repository, session_repository, cache=None,
                 event_repository=None, reservation_repository=None):
        self.space_repository = space_repository
        self.vehicle_repository = vehicle_repository
        self.tariff_repository = tariff_repository
        self.session_repository = session_repository
        self.cache = cache
        self.event_repository = event_repository  # None -> no events recorded
        self.reservation_repository = reservation_repository  # None -> reserved spaces cannot be entered

    async def entry(self, data, user):
        # Dropping None keeps fingerprints of requests sent before reservation_id existed unchanged.
        values = {key: value for key, value in data.model_dump().items() if value is not None}
        fingerprint = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
        existing = await self.session_repository.find_by_idempotency_key(user["id"], data.idempotency_key)
        if existing:
            if existing["request_fingerprint"] != fingerprint:
                raise ParkingSessionError("La clave de idempotencia ya se usó con otros datos", 409)
            return existing

        await sync_reserved_spaces(self.space_repository, self.cache, data.parking_id)
        reservation_id = getattr(data, "reservation_id", None)
        try:
            space = await self.space_repository.find_by_id(data.space_id)
            vehicle = await self.vehicle_repository.find_by_id(data.vehicle_id)
            tariff = await self.tariff_repository.find_by_id(data.tariff_id)
        except (ValueError, TypeError):
            space = vehicle = tariff = None
        if space is None or vehicle is None or tariff is None:
            raise ParkingSessionError("Espacio, vehículo o tarifa no encontrados", 404)
        if space["parking_id"] != data.parking_id:
            raise ParkingSessionError("El espacio no pertenece a la sede indicada", 422)
        if user.get("role") not in {"manager", "admin"} and vehicle["user_id"] != user["id"]:
            raise ParkingSessionError("El vehículo no pertenece al usuario", 403)
        if vehicle["vehicle_type"] not in space["allowed_vehicle_types"]:
            raise ParkingSessionError("El espacio no admite este tipo de vehículo", 409)
        if space["status"] not in ("available", "reserved"):
            raise ParkingSessionError("El espacio no está disponible", 409)
        # The owner's hold must be checked for a reserved space or whenever a reservation id is sent.
        reservation = None
        if space["status"] == "reserved" or reservation_id:
            reservation = await self._holding_reservation(data.space_id, vehicle["user_id"], reservation_id)
            if reservation is None:
                if reservation_id:
                    raise ParkingSessionError("La reserva indicada no está vigente para este espacio y usuario", 409)
                raise ParkingSessionError("El espacio está reservado; solo puede ingresar el titular de una reserva vigente", 409)
        if tariff["parking_id"] != data.parking_id or tariff["vehicle_type"] != vehicle["vehicle_type"] or not tariff["active"]:
            raise ParkingSessionError("La tarifa no está activa o no aplica a este vehículo y sede", 422)
        if await self.session_repository.find_active_by_vehicle(data.vehicle_id):
            raise ParkingSessionError("El vehículo ya tiene una sesión activa", 409)

        if self.cache and not await self.cache.acquire_space_lock(data.space_id, data.idempotency_key, 15):
            raise ParkingSessionError("Hay otra operación registrando este espacio; intenta de nuevo", 409)
        try:
            entry_at = datetime.now(timezone.utc)
            snapshot = {key: tariff[key] for key in
                        ("name", "vehicle_type", "currency", "hourly_rate", "reservation_rate", "billing_increment_minutes")}
            try:
                result = await self.session_repository.create_active({
                    "parking_id": data.parking_id, "space_id": data.space_id, "user_id": vehicle["user_id"],
                    "created_by": user["id"],
                    "vehicle_id": data.vehicle_id, "tariff_id": data.tariff_id,
                    "tariff_snapshot": snapshot, "entry_at": entry_at, "status": "active",
                    "payment_status": "pending", "idempotency_key": data.idempotency_key,
                    "request_fingerprint": fingerprint, "created_at": entry_at, "updated_at": entry_at,
                })
            except RepositoryConflictError as exc:
                # A concurrent retry using the same key should return the original session.
                existing = await self.session_repository.find_by_idempotency_key(user["id"], data.idempotency_key)
                if existing and existing.get("request_fingerprint") == fingerprint:
                    return existing
                raise ParkingSessionError(str(exc), 409) from exc
            if self.cache:
                await self.cache.invalidate_parking_spaces(data.parking_id)
                await self.cache.track_deadline(ALERT_SESSIONS_ZSET, result["id"], result["entry_at"].timestamp())
            await record_event(self.event_repository, "session.entry", data.parking_id, result["id"], user["id"],
                               {"space_id": data.space_id, "vehicle_id": data.vehicle_id})
            if reservation is not None:
                await self.reservation_repository.mark_completed(reservation["id"], result["id"])
                if self.cache:
                    await self.cache.untrack(ALERT_RESERVATIONS_ZSET, reservation["id"])
                await record_event(self.event_repository, "reservation.completed", data.parking_id,
                                   reservation["id"], vehicle["user_id"],
                                   {"session_id": result["id"], "space_id": data.space_id})
            return result
        finally:
            if self.cache:
                await self.cache.release_space_lock(data.space_id, data.idempotency_key)

    async def _holding_reservation(self, space_id, owner_id, reservation_id):
        """The owner's pending/confirmed reservation whose hold window contains now, or None."""
        if self.reservation_repository is None:
            return None
        try:
            return await self.reservation_repository.find_entry_reservation(
                space_id, user_id=owner_id, now=datetime.now(timezone.utc),
                hold_minutes=settings.RESERVATION_HOLD_MINUTES_BEFORE,
                grace_minutes=settings.RESERVATION_CONFIRM_GRACE_MINUTES, reservation_id=reservation_id,
            )
        except (ValueError, TypeError):
            return None

    async def exit(self, session_id, user):
        try:
            session = await self.session_repository.find_by_id(session_id)
        except (ValueError, TypeError):
            session = None
        if session is None:
            raise ParkingSessionError("Sesión no encontrada", 404)
        if user.get("role") not in {"manager", "admin"} and session["user_id"] != user["id"]:
            raise ParkingSessionError("No puedes cerrar la sesión de otro usuario", 403)
        if session["status"] != "active":
            raise ParkingSessionError("La sesión ya está cerrada", 409)

        exit_at = datetime.now(timezone.utc)
        entry_at = session["entry_at"]
        # Older Mongo records or alternate drivers may return naive UTC datetimes.
        if entry_at.tzinfo is None or entry_at.utcoffset() is None:
            entry_at = entry_at.replace(tzinfo=timezone.utc)
        else:
            entry_at = entry_at.astimezone(timezone.utc)
        elapsed_seconds = max(0, (exit_at - entry_at).total_seconds())
        duration_minutes = max(1, ceil(elapsed_seconds / 60))
        increment = session["tariff_snapshot"]["billing_increment_minutes"]
        billed_increments = ceil(duration_minutes / increment)
        hourly_rate = Decimal(str(session["tariff_snapshot"]["hourly_rate"]))
        total = (hourly_rate * billed_increments * Decimal(increment) / Decimal(60)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        try:
            completed = await self.session_repository.close_active(session_id, exit_at, duration_minutes, total)
        except (ValueError, TypeError):
            completed = None
        if completed is None:
            raise ParkingSessionError("La sesión ya fue cerrada", 409)
        if self.cache:
            await self.cache.invalidate_parking_spaces(session["parking_id"])
            await self.cache.untrack(ALERT_SESSIONS_ZSET, session_id)
        await sync_reserved_spaces(self.space_repository, self.cache, session["parking_id"])
        await record_event(self.event_repository, "session.exit", session["parking_id"], session_id, user["id"],
                           {"duration_minutes": duration_minutes, "total_amount": str(total)})
        return completed

    async def list_sessions(self, user, parking_id=None, status=None):
        is_manager = user.get("role") in {"manager", "admin"}
        try:
            return await self.session_repository.find(
                user_id=None if is_manager else user["id"], parking_id=parking_id, status=status,
            )
        except (ValueError, TypeError) as exc:
            raise ParkingSessionError("Identificador inválido", 422) from exc

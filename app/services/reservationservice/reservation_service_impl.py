import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from math import ceil
from app.config.settings import settings
from app.database.redis_cache import ALERT_RESERVATIONS_ZSET
from app.repositories.ports import RepositoryConflictError
from app.services.eventservice.event_recorder import record_event
from app.services.parkingspaceservice.reserved_spaces import sync_reserved_spaces
from app.services.reservationservice.reservation_service import ReservationService
from app.services.reservationservice.reservation_errors import ReservationError


MANAGER_ROLES = {"manager", "admin"}


class ReservationServiceImpl(ReservationService):
    def __init__(self, space_repository, vehicle_repository, tariff_repository, reservation_repository, cache=None,
                 event_repository=None):
        self.space_repository = space_repository
        self.vehicle_repository = vehicle_repository
        self.tariff_repository = tariff_repository
        self.reservation_repository = reservation_repository
        self.cache = cache
        self.event_repository = event_repository  # None -> no events recorded

    async def create(self, data, user):
        await self.resolve_no_shows()
        values = data.model_dump()
        fingerprint = hashlib.sha256(json.dumps({k: str(v) for k, v in values.items() if k != "idempotency_key"}, sort_keys=True).encode()).hexdigest()
        existing = await self.reservation_repository.find_by_idempotency_key(user["id"], data.idempotency_key)
        if existing:
            if existing.get("request_fingerprint") != fingerprint:
                raise ReservationError("La clave de idempotencia ya se usó con otros datos", 409)
            return existing
        try:
            space = await self.space_repository.find_by_id(data.space_id)
            vehicle = await self.vehicle_repository.find_by_id(data.vehicle_id)
            tariff = await self.tariff_repository.find_by_id(data.tariff_id)
        except (ValueError, TypeError):
            space = vehicle = tariff = None
        if space is None or vehicle is None or tariff is None:
            raise ReservationError("Espacio, vehículo o tarifa no encontrados", 404)
        if vehicle["user_id"] != user["id"]:
            raise ReservationError("El vehículo no pertenece al usuario", 403)
        # "reserved" only means another hold window is active; overlaps are checked by time below.
        if space["status"] not in ("available", "reserved") or vehicle["vehicle_type"] not in space["allowed_vehicle_types"]:
            raise ReservationError("El espacio no admite el vehículo o no está disponible", 409)
        if tariff["parking_id"] != space["parking_id"] or tariff["vehicle_type"] != vehicle["vehicle_type"] or not tariff["active"]:
            raise ReservationError("La tarifa no aplica a este espacio y vehículo", 422)
        if await self.reservation_repository.has_overlap(data.space_id, data.starts_at, data.ends_at):
            raise ReservationError("El espacio ya está reservado en ese horario", 409)
        if self.cache and not await self.cache.acquire_space_lock(data.space_id, data.idempotency_key, 15):
            raise ReservationError("Hay otra operación reservando este espacio; intenta de nuevo", 409)
        try:
            duration = (data.ends_at - data.starts_at).total_seconds() / 60
            increments = ceil(duration / tariff["billing_increment_minutes"])
            total = Decimal(str(tariff["reservation_rate"])) + Decimal(str(tariff["hourly_rate"])) * increments * Decimal(tariff["billing_increment_minutes"]) / Decimal(60)
            try:
                reservation = await self.reservation_repository.create({
                    "parking_id": space["parking_id"], "space_id": data.space_id, "user_id": user["id"],
                    "created_by": user["id"],
                    "vehicle_id": data.vehicle_id, "tariff_id": data.tariff_id,
                    "tariff_snapshot": {k: tariff[k] for k in ("name", "vehicle_type", "currency", "hourly_rate", "reservation_rate", "billing_increment_minutes")},
                    "estimated_total": total, "starts_at": data.starts_at, "ends_at": data.ends_at,
                    "status": "pending", "idempotency_key": data.idempotency_key,
                    "request_fingerprint": fingerprint, "created_at": datetime.now(timezone.utc),
                    "updated_at": datetime.now(timezone.utc),
                })
                if self.cache:
                    deadline = data.starts_at + timedelta(minutes=settings.RESERVATION_CONFIRM_GRACE_MINUTES)
                    await self.cache.track_deadline(ALERT_RESERVATIONS_ZSET, reservation["id"], deadline.timestamp())
                await record_event(self.event_repository, "reservation.created", space["parking_id"], reservation["id"],
                                   user["id"], {"space_id": data.space_id, "starts_at": data.starts_at,
                                                "ends_at": data.ends_at})
                await sync_reserved_spaces(self.space_repository, self.cache, space["parking_id"])
                return reservation
            except RepositoryConflictError as exc:
                raise ReservationError(str(exc), 409) from exc
        finally:
            if self.cache:
                await self.cache.release_space_lock(data.space_id, data.idempotency_key)

    async def list_mine(self, user):
        await self.resolve_no_shows()
        return await self.reservation_repository.find_by_user(user["id"])

    async def cancel(self, reservation_id, user, reason):
        # Non-managers only match their own reservations; a miss is 404 for them, like confirm.
        owner_id = None if user.get("role") in MANAGER_ROLES else user["id"]
        try:
            result = await self.reservation_repository.cancel(reservation_id, cancelled_by=user["id"], reason=reason,
                                                              owner_id=owner_id)
        except (ValueError, TypeError):
            result = None
        if result is None:
            raise ReservationError("Reserva no encontrada o ya cancelada", 404)
        if self.cache:
            await self.cache.untrack(ALERT_RESERVATIONS_ZSET, reservation_id)
        await record_event(self.event_repository, "reservation.cancelled", result.get("parking_id"), reservation_id,
                           user["id"], {"reason": reason})
        await sync_reserved_spaces(self.space_repository, self.cache, result.get("parking_id"))
        return result

    async def confirm(self, reservation_id, user):
        # Resolving first makes a pending reservation past its deadline unconfirmable (404).
        await self.resolve_no_shows()
        try:
            result = await self.reservation_repository.confirm(reservation_id, user["id"])
        except (ValueError, TypeError):
            result = None
        if result is None:
            raise ReservationError("Reserva no encontrada, no pendiente o no pertenece al usuario", 404)
        if self.cache:
            await self.cache.untrack(ALERT_RESERVATIONS_ZSET, reservation_id)
        await record_event(self.event_repository, "reservation.confirmed", result.get("parking_id"), reservation_id,
                           user["id"])
        await sync_reserved_spaces(self.space_repository, self.cache, result.get("parking_id"))
        return result

    async def resolve_no_shows(self):
        now = datetime.now(timezone.utc)
        resolved = await self.reservation_repository.resolve_no_shows(now, settings.RESERVATION_CONFIRM_GRACE_MINUTES)
        for reservation in resolved:
            if self.cache:
                await self.cache.untrack(ALERT_RESERVATIONS_ZSET, reservation["id"])
            await record_event(self.event_repository, "reservation.no_show", reservation["parking_id"],
                               reservation["id"], reservation["user_id"])
        for parking_id in {reservation["parking_id"] for reservation in resolved}:
            await sync_reserved_spaces(self.space_repository, self.cache, parking_id)
        return resolved

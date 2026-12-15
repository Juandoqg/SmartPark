import json
from datetime import timedelta
from uuid import uuid4
from app.database.postgres import PostgresDB, as_uuid, translate_constraint_errors
from app.repositories.ports import RepositoryConflictError
from app.repositories.reservations.reservation_repository import ReservationRepository


def _row(row):
    if row is None:
        return None
    item = dict(row)
    for key in ("id", "parking_id", "space_id", "user_id", "vehicle_id", "tariff_id", "cancelled_by", "session_id"):
        if item.get(key) is not None:
            item[key] = str(item[key])
    if isinstance(item.get("tariff_snapshot"), str):
        item["tariff_snapshot"] = json.loads(item["tariff_snapshot"])
    return item


class PostgresReservationRepository(ReservationRepository):
    async def find_by_idempotency_key(self, user_id, key):
        async with PostgresDB.get_pool().acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM reservations WHERE user_id=$1 AND idempotency_key=$2", as_uuid(user_id), key)
        return _row(row)

    async def has_overlap(self, space_id, starts_at, ends_at):
        async with PostgresDB.get_pool().acquire() as conn:
            return await conn.fetchval("""SELECT EXISTS(SELECT 1 FROM reservations WHERE space_id=$1 AND status IN ('pending','confirmed')
                AND starts_at < $3 AND ends_at > $2)""", as_uuid(space_id), starts_at, ends_at)

    @translate_constraint_errors
    async def create(self, data):
        async with PostgresDB.get_pool().acquire() as conn:
            async with conn.transaction():
                await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", data["space_id"])
                if await conn.fetchval("""SELECT EXISTS(SELECT 1 FROM reservations WHERE space_id=$1 AND status IN ('pending','confirmed')
                    AND starts_at < $3 AND ends_at > $2)""", as_uuid(data["space_id"]), data["starts_at"], data["ends_at"]):
                    raise RepositoryConflictError("El espacio ya está reservado en ese horario")
                row = await conn.fetchrow("""INSERT INTO reservations
                    (id, parking_id, space_id, user_id, created_by, vehicle_id, tariff_id, tariff_snapshot, estimated_total,
                     starts_at, ends_at, status, idempotency_key, request_fingerprint)
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8::jsonb,$9,$10,$11,$12,$13,$14) RETURNING *""",
                    uuid4(), as_uuid(data["parking_id"]), as_uuid(data["space_id"]), as_uuid(data["user_id"]),
                    as_uuid(data.get("created_by", data["user_id"])), as_uuid(data["vehicle_id"]), as_uuid(data["tariff_id"]),
                    # The pool's jsonb codec serializes the dict; json.dumps here would double-encode it.
                    data["tariff_snapshot"],
                    data["estimated_total"], data["starts_at"], data["ends_at"], data["status"],
                    data["idempotency_key"], data["request_fingerprint"])
        return _row(row)

    async def find_by_user(self, user_id):
        async with PostgresDB.get_pool().acquire() as conn:
            rows = await conn.fetch("SELECT * FROM reservations WHERE user_id=$1 ORDER BY starts_at DESC", as_uuid(user_id))
        return [_row(row) for row in rows]

    async def cancel(self, reservation_id, cancelled_by, reason, owner_id=None):
        async with PostgresDB.get_pool().acquire() as conn:
            row = await conn.fetchrow("""UPDATE reservations SET status='cancelled', cancelled_by=$2, cancelled_at=NOW(),
                cancellation_reason=$3, updated_at=NOW()
                WHERE id=$1 AND ($4::uuid IS NULL OR user_id=$4) AND status IN ('pending','confirmed') RETURNING *""",
                as_uuid(reservation_id), as_uuid(cancelled_by), reason, as_uuid(owner_id) if owner_id is not None else None)
        return _row(row)

    async def confirm(self, reservation_id, user_id):
        async with PostgresDB.get_pool().acquire() as conn:
            row = await conn.fetchrow("""UPDATE reservations SET status='confirmed', updated_at=NOW()
                WHERE id=$1 AND user_id=$2 AND status='pending' RETURNING *""", as_uuid(reservation_id), as_uuid(user_id))
        return _row(row)

    async def find_entry_reservation(self, space_id, user_id, now, hold_minutes, grace_minutes, reservation_id=None):
        values = [as_uuid(space_id), as_uuid(user_id), now + timedelta(minutes=hold_minutes), now,
                  now - timedelta(minutes=grace_minutes)]
        id_clause = ""
        if reservation_id:
            values.append(as_uuid(reservation_id))
            id_clause = f" AND id=${len(values)}"
        async with PostgresDB.get_pool().acquire() as conn:
            row = await conn.fetchrow(f"""SELECT * FROM reservations WHERE space_id=$1 AND user_id=$2
                AND status IN ('pending','confirmed') AND starts_at <= $3 AND ends_at > $4
                AND (status='confirmed' OR starts_at >= $5){id_clause} LIMIT 1""", *values)
        return _row(row)

    async def mark_completed(self, reservation_id, session_id):
        async with PostgresDB.get_pool().acquire() as conn:
            row = await conn.fetchrow("""UPDATE reservations SET status='completed', session_id=$2, resolved_at=NOW(), updated_at=NOW()
                WHERE id=$1 AND status IN ('pending','confirmed') RETURNING *""", as_uuid(reservation_id), as_uuid(session_id))
        return _row(row)

    async def resolve_no_shows(self, now, grace_minutes):
        async with PostgresDB.get_pool().acquire() as conn:
            rows = await conn.fetch("""UPDATE reservations SET status='no_show', resolved_at=$1, updated_at=$1
                WHERE (status='confirmed' AND ends_at <= $1) OR (status='pending' AND starts_at < $2)
                RETURNING id, parking_id, user_id""", now, now - timedelta(minutes=grace_minutes))
        return [{"id": str(row["id"]), "parking_id": str(row["parking_id"]), "user_id": str(row["user_id"])}
                for row in rows]

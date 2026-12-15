from datetime import timedelta
from uuid import uuid4

from app.database.postgres import PostgresDB, as_uuid, translate_constraint_errors
from app.repositories.parking_spaces.parking_space_repository import ParkingSpaceRepository


def _serialize(row):
    if row is None:
        return None
    result = dict(row)
    result["id"] = str(result.pop("id"))
    result["parking_id"] = str(result["parking_id"])
    return result


class PostgresParkingSpaceRepository(ParkingSpaceRepository):
    @translate_constraint_errors
    async def create(self, data: dict):
        async with PostgresDB.get_pool().acquire() as connection:
            row = await connection.fetchrow(
                "INSERT INTO parking_spaces (id, parking_id, zone_id, zone_name, space_code, allowed_vehicle_types, status) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7) RETURNING *",
                uuid4(), as_uuid(data["parking_id"]), data["zone_id"], data["zone_name"], data["space_code"],
                data["allowed_vehicle_types"], data["status"],
            )
        return _serialize(row)

    async def find_by_id(self, space_id: str):
        async with PostgresDB.get_pool().acquire() as connection:
            row = await connection.fetchrow("SELECT * FROM parking_spaces WHERE id=$1", as_uuid(space_id))
        return _serialize(row)

    async def find_by_parking(self, parking_id: str, status: str | None = None, vehicle_type: str | None = None):
        conditions = ["parking_id=$1"]
        values = [as_uuid(parking_id)]
        if status:
            values.append(status)
            conditions.append(f"status=${len(values)}")
        if vehicle_type:
            values.append(vehicle_type)
            conditions.append(f"${len(values)} = ANY(allowed_vehicle_types)")
        async with PostgresDB.get_pool().acquire() as connection:
            rows = await connection.fetch(
                f"SELECT * FROM parking_spaces WHERE {' AND '.join(conditions)} ORDER BY space_code", *values
            )
        return [_serialize(row) for row in rows]

    async def sync_reserved(self, parking_id, now, hold_minutes, grace_minutes):
        values = [now, now + timedelta(minutes=hold_minutes), now - timedelta(minutes=grace_minutes)]
        scope_reservations, scope_spaces = "", ""
        if parking_id:
            values.append(as_uuid(parking_id))
            scope_reservations = " AND parking_id=$4"
            scope_spaces = " AND parking_id=$4"
        # Pending reservations past the confirm grace are expired by the reservation service, so they do not hold.
        async with PostgresDB.get_pool().acquire() as connection:
            rows = await connection.fetch(f"""
                WITH held AS (
                    SELECT DISTINCT space_id FROM reservations
                    WHERE status IN ('pending','confirmed') AND starts_at <= $2 AND ends_at > $1
                      AND (status='confirmed' OR starts_at >= $3){scope_reservations}),
                reserved AS (
                    UPDATE parking_spaces SET status='reserved', updated_at=$1
                    WHERE status='available' AND id IN (SELECT space_id FROM held){scope_spaces}
                    RETURNING parking_id),
                released AS (
                    UPDATE parking_spaces SET status='available', updated_at=$1
                    WHERE status='reserved' AND id NOT IN (SELECT space_id FROM held){scope_spaces}
                    RETURNING parking_id)
                SELECT parking_id FROM reserved UNION SELECT parking_id FROM released""", *values)
        return sorted({str(row["parking_id"]) for row in rows})

    @translate_constraint_errors
    async def update(self, space_id: str, data: dict):
        # updated_at is always set by the SQL below (NOW()), so the service's value is ignored.
        data = {field: value for field, value in data.items() if field != "updated_at"}
        if not data:
            return await self.find_by_id(space_id)
        allowed = {"zone_id", "zone_name", "space_code", "allowed_vehicle_types", "status"}
        if not set(data) <= allowed:
            raise ValueError("Unsupported parking space fields")
        values = [as_uuid(space_id), *data.values()]
        assignments = ", ".join(f"{field}=${index}" for index, field in enumerate(data, start=2))
        async with PostgresDB.get_pool().acquire() as connection:
            row = await connection.fetchrow(
                f"UPDATE parking_spaces SET {assignments}, updated_at=NOW() WHERE id=$1 RETURNING *", *values
            )
        return _serialize(row)

    async def delete(self, space_id: str):
        async with PostgresDB.get_pool().acquire() as connection:
            result = await connection.execute("DELETE FROM parking_spaces WHERE id=$1", as_uuid(space_id))
        return result.endswith(" 1")

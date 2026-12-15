from app.database.postgres import PostgresDB, as_uuid
from app.repositories.reports.report_repository import ReportRepository

WEEKDAY_NAMES = {
    1: "Monday",
    2: "Tuesday",
    3: "Wednesday",
    4: "Thursday",
    5: "Friday",
    6: "Saturday",
    7: "Sunday",
}


def _where(alias, *, parking_id=None, status=None, date_from=None, date_to=None, date_column="entry_at"):
    conditions, values = [], []
    if parking_id:
        values.append(as_uuid(parking_id))
        conditions.append(f"{alias}.parking_id=${len(values)}")
    if status is not None:
        values.append(status)
        conditions.append(f"{alias}.status=${len(values)}")
    if date_from is not None:
        values.append(date_from)
        conditions.append(f"{alias}.{date_column} >= ${len(values)}")
    if date_to is not None:
        values.append(date_to)
        conditions.append(f"{alias}.{date_column} < ${len(values)}")
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    return where, values


def _as_float(value):
    return float(value) if value is not None else None


class PostgresReportRepository(ReportRepository):
    async def occupancy_by_parking(self, parking_id=None):
        values = []
        where = ""
        if parking_id:
            values.append(as_uuid(parking_id))
            where = "WHERE spaces.parking_id=$1"

        async with PostgresDB.get_pool().acquire() as connection:
            rows = await connection.fetch(f"""
                SELECT spaces.parking_id,
                       parkings.name AS parking_name,
                       parkings.city,
                       COUNT(*)::INTEGER AS total_spaces,
                       COUNT(*) FILTER (WHERE spaces.status='available')::INTEGER AS available,
                       COUNT(*) FILTER (WHERE spaces.status='occupied')::INTEGER AS occupied,
                       COUNT(*) FILTER (WHERE spaces.status='reserved')::INTEGER AS reserved,
                       COUNT(*) FILTER (WHERE spaces.status='out_of_service')::INTEGER AS out_of_service,
                       CASE
                           WHEN COUNT(*) FILTER (WHERE spaces.status <> 'out_of_service') > 0
                           THEN ROUND(
                               COUNT(*) FILTER (WHERE spaces.status='occupied')::NUMERIC * 100 /
                               COUNT(*) FILTER (WHERE spaces.status <> 'out_of_service'), 2
                           )
                           ELSE 0
                       END AS occupancy_rate
                FROM parking_spaces AS spaces
                LEFT JOIN parkings ON parkings.id=spaces.parking_id
                {where}
                GROUP BY spaces.parking_id, parkings.name, parkings.city
                ORDER BY parkings.name, spaces.parking_id
            """, *values)

        return [
            {
                "parking_id": str(row["parking_id"]),
                "parking_name": row["parking_name"],
                "city": row["city"],
                "total_spaces": row["total_spaces"],
                "by_status": {
                    "available": row["available"],
                    "occupied": row["occupied"],
                    "reserved": row["reserved"],
                    "out_of_service": row["out_of_service"],
                },
                "occupancy_rate": float(row["occupancy_rate"]),
            }
            for row in rows
        ]

    async def peak_hours(self, parking_id=None, date_from=None, date_to=None):
        """Sessions started per hour (UTC) and ISO weekday, with their busiest buckets."""
        where, values = _where(
            "sessions", parking_id=parking_id, date_from=date_from, date_to=date_to, date_column="entry_at"
        )
        query = f"""
            WITH buckets AS (
                SELECT
                    EXTRACT(HOUR FROM sessions.entry_at AT TIME ZONE 'UTC')::INTEGER AS hour,
                    EXTRACT(ISODOW FROM sessions.entry_at AT TIME ZONE 'UTC')::INTEGER AS weekday,
                    sessions.status,
                    sessions.duration_minutes
                FROM parking_sessions AS sessions
                {where}
            )
            SELECT hour, weekday,
                   COUNT(*)::INTEGER AS sessions,
                   COUNT(*) FILTER (WHERE status='completed')::INTEGER AS completed_sessions,
                   ROUND(AVG(duration_minutes)::NUMERIC, 2) AS average_duration_minutes
            FROM buckets
            GROUP BY GROUPING SETS ((hour), (weekday), ())
        """
        async with PostgresDB.get_pool().acquire() as connection:
            rows = await connection.fetch(query, *values)

        by_hour, by_weekday, total = [], [], {}
        for row in rows:
            counts = {
                "sessions": row["sessions"],
                "completed_sessions": row["completed_sessions"],
                "average_duration_minutes": _as_float(row["average_duration_minutes"]),
            }
            if row["hour"] is not None and row["weekday"] is None:
                by_hour.append({"hour": row["hour"], **counts})
            elif row["weekday"] is not None and row["hour"] is None:
                by_weekday.append({
                    "weekday": row["weekday"],
                    "weekday_name": WEEKDAY_NAMES[row["weekday"]],
                    **counts,
                })
            else:
                total = {
                    "total_sessions": row["sessions"],
                    "average_duration_minutes": counts["average_duration_minutes"],
                }
        by_hour.sort(key=lambda item: item["hour"])
        by_weekday.sort(key=lambda item: item["weekday"])
        return {
            "total_sessions": total.get("total_sessions", 0),
            "average_duration_minutes": total.get("average_duration_minutes"),
            "by_hour": by_hour,
            "by_weekday": by_weekday,
            "peak_hour": max(by_hour, key=lambda item: (item["sessions"], -item["hour"])) if by_hour else None,
            "peak_weekday": (
                max(by_weekday, key=lambda item: (item["sessions"], -item["weekday"])) if by_weekday else None
            ),
        }

    async def sessions(self, parking_id=None, status=None, date_from=None, date_to=None, limit=100):
        """Session history (newest first) plus duration and status totals."""
        where, values = _where(
            "sessions", parking_id=parking_id, status=status,
            date_from=date_from, date_to=date_to, date_column="entry_at",
        )
        summary_query = f"""
            SELECT COUNT(*)::INTEGER AS total_sessions,
                   COUNT(*) FILTER (WHERE sessions.status='active')::INTEGER AS active_sessions,
                   COUNT(*) FILTER (WHERE sessions.status='completed')::INTEGER AS completed_sessions,
                   ROUND(AVG(sessions.duration_minutes)::NUMERIC, 2) AS average_duration_minutes
            FROM parking_sessions AS sessions
            {where}
        """
        history_query = f"""
            SELECT sessions.id AS session_id,
                   sessions.parking_id,
                   parkings.name AS parking_name,
                   parkings.city,
                   sessions.space_id,
                   sessions.vehicle_id,
                   sessions.entry_at,
                   sessions.exit_at,
                   sessions.duration_minutes,
                   sessions.status,
                   sessions.total_amount
            FROM parking_sessions AS sessions
            LEFT JOIN parkings ON parkings.id = sessions.parking_id
            {where}
            ORDER BY sessions.entry_at DESC
            LIMIT ${len(values) + 1}
        """
        async with PostgresDB.get_pool().acquire() as connection:
            summary = await connection.fetchrow(summary_query, *values)
            rows = await connection.fetch(history_query, *values, limit)
        return {
            "total_sessions": summary["total_sessions"],
            "active_sessions": summary["active_sessions"],
            "completed_sessions": summary["completed_sessions"],
            "average_duration_minutes": _as_float(summary["average_duration_minutes"]),
            "sessions": [
                {
                    "session_id": str(row["session_id"]),
                    "parking_id": str(row["parking_id"]),
                    "parking_name": row["parking_name"],
                    "city": row["city"],
                    "space_id": str(row["space_id"]),
                    "vehicle_id": str(row["vehicle_id"]),
                    "entry_at": row["entry_at"],
                    "exit_at": row["exit_at"],
                    "duration_minutes": row["duration_minutes"],
                    "status": row["status"],
                    "total_amount": row["total_amount"],
                }
                for row in rows
            ],
        }

    async def reservations(self, parking_id=None, date_from=None, date_to=None):
        """Reservations classified as confirmed, cancelled or expired at query time."""
        where, values = _where(
            "reservations", parking_id=parking_id, date_from=date_from, date_to=date_to, date_column="starts_at"
        )
        query = f"""
            WITH classified AS (
                SELECT reservations.parking_id,
                       CASE
                           WHEN reservations.status = 'cancelled' THEN 'cancelled'
                           WHEN reservations.status = 'confirmed'
                                AND reservations.ends_at < NOW() THEN 'expired'
                           WHEN reservations.status = 'confirmed' THEN 'confirmed'
                           ELSE 'other'
                       END AS classification
                FROM reservations AS reservations
                {where}
            )
            SELECT classified.parking_id,
                   parkings.name AS parking_name,
                   parkings.city,
                   COUNT(*)::INTEGER AS total_reservations,
                   COUNT(*) FILTER (WHERE classification='confirmed')::INTEGER AS confirmed,
                   COUNT(*) FILTER (WHERE classification='cancelled')::INTEGER AS cancelled,
                   COUNT(*) FILTER (WHERE classification='expired')::INTEGER AS expired,
                   COUNT(*) FILTER (WHERE classification='other')::INTEGER AS other
            FROM classified
            LEFT JOIN parkings ON parkings.id = classified.parking_id
            GROUP BY GROUPING SETS ((classified.parking_id, parkings.name, parkings.city), ())
            ORDER BY parkings.name NULLS LAST, classified.parking_id NULLS LAST
        """
        async with PostgresDB.get_pool().acquire() as connection:
            rows = await connection.fetch(query, *values)

        summary, by_parking = {}, []
        for row in rows:
            counts = {
                "total_reservations": row["total_reservations"],
                "confirmed": row["confirmed"],
                "cancelled": row["cancelled"],
                "expired": row["expired"],
                "other": row["other"],
            }
            if row["parking_id"] is None:
                summary = counts
            else:
                by_parking.append({
                    "parking_id": str(row["parking_id"]),
                    "parking_name": row["parking_name"],
                    "city": row["city"],
                    **counts,
                })
        return {
            "total_reservations": summary.get("total_reservations", 0),
            "confirmed": summary.get("confirmed", 0),
            "cancelled": summary.get("cancelled", 0),
            "expired": summary.get("expired", 0),
            "other": summary.get("other", 0),
            "by_parking": by_parking,
        }

    async def comparison(self, date_from, date_to, parking_id=None):
        """Current occupancy and revenue in [date_from, date_to) side by side per parking."""
        occupancy = await self.occupancy_by_parking(parking_id)
        revenue = await self.revenue_by_parking(date_from, date_to, parking_id)
        rows = {}
        for item in occupancy:
            rows[item["parking_id"]] = {
                "parking_id": item["parking_id"],
                "parking_name": item.get("parking_name"),
                "city": item.get("city"),
                "total_spaces": item.get("total_spaces", 0),
                "by_status": dict(item.get("by_status") or {}),
                "occupancy_rate": item.get("occupancy_rate", 0),
                "completed_sessions": 0,
                "average_duration_minutes": None,
                "revenue_by_currency": {},
                "_duration_total": 0.0,
                "_duration_weight": 0,
            }
        for item in revenue:
            row = rows.get(item["parking_id"])
            if row is None:
                row = {
                    "parking_id": item["parking_id"],
                    "parking_name": item.get("parking_name"),
                    "city": item.get("city"),
                    "total_spaces": 0,
                    "by_status": {},
                    "occupancy_rate": 0,
                    "completed_sessions": 0,
                    "average_duration_minutes": None,
                    "revenue_by_currency": {},
                    "_duration_total": 0.0,
                    "_duration_weight": 0,
                }
                rows[item["parking_id"]] = row
            row["revenue_by_currency"][item.get("currency") or "unknown"] = item.get("revenue")
            sessions_count = item.get("completed_sessions") or 0
            row["completed_sessions"] += sessions_count
            average_duration = item.get("average_duration_minutes")
            if average_duration is not None and sessions_count:
                row["_duration_total"] += float(average_duration) * sessions_count
                row["_duration_weight"] += sessions_count
        result = []
        for row in rows.values():
            if row["_duration_weight"]:
                row["average_duration_minutes"] = round(row["_duration_total"] / row["_duration_weight"], 2)
            row.pop("_duration_total", None)
            row.pop("_duration_weight", None)
            result.append(row)
        result.sort(key=lambda item: (item.get("parking_name") or "", item["parking_id"]))
        return result

    async def revenue_by_parking(self, date_from, date_to, parking_id=None):
        values = [date_from, date_to]
        parking_filter = ""
        if parking_id:
            values.append(as_uuid(parking_id))
            parking_filter = f"AND sessions.parking_id=${len(values)}"

        async with PostgresDB.get_pool().acquire() as connection:
            rows = await connection.fetch(f"""
                SELECT sessions.parking_id,
                       parkings.name AS parking_name,
                       parkings.city,
                       COALESCE(sessions.tariff_snapshot->>'currency', 'COP') AS currency,
                       SUM(sessions.total_amount) AS revenue,
                       COUNT(*)::INTEGER AS completed_sessions,
                       ROUND(AVG(sessions.duration_minutes)::NUMERIC, 2) AS average_duration_minutes
                FROM parking_sessions AS sessions
                LEFT JOIN parkings ON parkings.id=sessions.parking_id
                WHERE sessions.status='completed'
                  AND sessions.exit_at >= $1 AND sessions.exit_at < $2
                  {parking_filter}
                GROUP BY sessions.parking_id, parkings.name, parkings.city,
                         COALESCE(sessions.tariff_snapshot->>'currency', 'COP')
                ORDER BY revenue DESC, sessions.parking_id
            """, *values)

        return [
            {
                "parking_id": str(row["parking_id"]),
                "parking_name": row["parking_name"],
                "city": row["city"],
                "currency": row["currency"],
                "revenue": row["revenue"],
                "completed_sessions": row["completed_sessions"],
                "average_duration_minutes": (
                    float(row["average_duration_minutes"])
                    if row["average_duration_minutes"] is not None else None
                ),
            }
            for row in rows
        ]

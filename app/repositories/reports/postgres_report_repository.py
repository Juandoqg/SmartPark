from app.database.postgres import PostgresDB, as_uuid
from app.repositories.reports.report_repository import ReportRepository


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

    # The remaining reports are MongoDB aggregations only; the service maps this to 501.
    async def peak_hours(self, start=None, end=None, parking_id=None):
        raise NotImplementedError

    async def sessions_summary(self, start=None, end=None, parking_id=None):
        raise NotImplementedError

    async def reservations_summary(self, start=None, end=None, parking_id=None):
        raise NotImplementedError

    async def parkings_comparison(self, start=None, end=None):
        raise NotImplementedError

    async def users_behaviour(self, start=None, end=None, parking_id=None, limit=20):
        raise NotImplementedError

    async def occupancy_timeline(self, first_bucket_start, bucket_count, bucket, parking_id=None):
        raise NotImplementedError

from datetime import datetime, timedelta, timezone

from app.config.settings import settings
from app.database.redis_cache import ALERT_RESERVATIONS_ZSET, ALERT_SESSIONS_ZSET
from app.services.alertservice.alert_errors import AlertError
from app.services.alertservice.alert_service import AlertService


class AlertServiceImpl(AlertService):
    def __init__(self, alert_repository, cache=None):
        self.alert_repository = alert_repository  # None under the PostgreSQL backend -> AlertError 501
        self.cache = cache

    async def reservations_expiring(self, within_minutes):
        self._require_repository()
        now = datetime.now(timezone.utc)
        window_end = now + timedelta(minutes=within_minutes)
        grace = timedelta(minutes=settings.RESERVATION_CONFIRM_GRACE_MINUTES)
        ids = await self._due_ids(ALERT_RESERVATIONS_ZSET, now.timestamp(), window_end.timestamp())
        if not ids:
            # Mongo fallback (Redis down or ZSET empty after a restart): the deadline window as a starts_at window.
            found = await self.alert_repository.find_pending_reservations_starting_between(now - grace, window_end - grace)
        else:
            found = await self.alert_repository.find_pending_reservations_by_ids(ids)
        return [self._reservation_alert(item, grace, now) for item in self._unique(found)]

    async def long_sessions(self, over_minutes):
        self._require_repository()
        now = datetime.now(timezone.utc)
        threshold = now - timedelta(minutes=over_minutes)
        ids = await self._due_ids(ALERT_SESSIONS_ZSET, float("-inf"), threshold.timestamp())
        if not ids:
            found = await self.alert_repository.find_active_sessions_entered_before(threshold)
        else:
            found = await self.alert_repository.find_active_sessions_by_ids(ids)
        return [self._session_alert(item, now) for item in self._unique(found)]

    def _require_repository(self):
        if self.alert_repository is None:
            raise AlertError("Alerts are only available with the MongoDB backend", 501)

    @staticmethod
    def _unique(items):
        return list({item["id"]: item for item in items}.values())

    async def _due_ids(self, zset, min_score, max_score):
        if self.cache is None:
            return None
        return await self.cache.due_between(zset, min_score, max_score)

    @staticmethod
    def _reservation_alert(item, grace, now):
        deadline = item["starts_at"] + grace
        return {
            "reservation_id": item["id"], "parking_id": item["parking_id"], "space_id": item["space_id"],
            "user_id": item["user_id"], "starts_at": item["starts_at"], "confirm_deadline": deadline,
            "minutes_remaining": int((deadline - now).total_seconds() // 60),
        }

    @staticmethod
    def _session_alert(item, now):
        return {
            "session_id": item["id"], "parking_id": item["parking_id"], "space_id": item["space_id"],
            "vehicle_id": item["vehicle_id"], "user_id": item["user_id"], "entry_at": item["entry_at"],
            "duration_minutes": int((now - item["entry_at"]).total_seconds() // 60),
        }

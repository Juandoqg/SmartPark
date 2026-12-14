from app.repositories.alerts.alert_repository import AlertRepository


class MongoAlertRepository(AlertRepository):
    async def find_pending_reservations_by_ids(self, ids):
        raise NotImplementedError("T4")

    async def find_pending_reservations_starting_between(self, starts_min, starts_max):
        raise NotImplementedError("T4")

    async def find_active_sessions_by_ids(self, ids):
        raise NotImplementedError("T4")

    async def find_active_sessions_entered_before(self, entry_before):
        raise NotImplementedError("T4")

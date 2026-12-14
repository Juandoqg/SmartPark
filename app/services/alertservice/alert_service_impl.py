from app.services.alertservice.alert_service import AlertService


class AlertServiceImpl(AlertService):
    def __init__(self, alert_repository, cache=None):
        self.alert_repository = alert_repository  # None under the PostgreSQL backend -> AlertError 501
        self.cache = cache

    async def reservations_expiring(self, within_minutes):
        raise NotImplementedError("T4")

    async def long_sessions(self, over_minutes):
        raise NotImplementedError("T4")

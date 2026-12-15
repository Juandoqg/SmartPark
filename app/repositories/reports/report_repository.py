from abc import ABC, abstractmethod


class ReportRepository(ABC):
    @abstractmethod
    async def occupancy_by_parking(self, parking_id=None): ...
    @abstractmethod
    async def revenue_by_parking(self, date_from, date_to, parking_id=None): ...
    @abstractmethod
    async def peak_hours(self, start=None, end=None, parking_id=None):
        """Session entries grouped by ISO day of week and hour, sorted by count desc."""
    @abstractmethod
    async def sessions_summary(self, start=None, end=None, parking_id=None):
        """Per parking: total/completed sessions and avg/min/max duration minutes."""
    @abstractmethod
    async def reservations_summary(self, start=None, end=None, parking_id=None):
        """Per parking: reservation counts by status."""
    @abstractmethod
    async def parkings_comparison(self, start=None, end=None):
        """Per parking: revenue, sessions count and current occupancy rate."""
    @abstractmethod
    async def users_behaviour(self, start=None, end=None, parking_id=None, limit=20):
        """Per user: sessions, spend, average duration and reservation cancellations, by spend desc."""
    @abstractmethod
    async def occupancy_timeline(self, first_bucket_start, bucket_count, bucket, parking_id=None):
        """Per bucket (hour or day, from first_bucket_start): active sessions and occupancy rate, empty buckets included."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class OccupancyReportItem(BaseModel):
    parking_id: str
    parking_name: str | None = None
    city: str | None = None
    total_spaces: int
    by_status: dict[str, int]
    occupancy_rate: float


class RevenueReportItem(BaseModel):
    parking_id: str
    parking_name: str | None = None
    city: str | None = None
    currency: str | None = None
    revenue: Decimal
    completed_sessions: int
    average_duration_minutes: float | None = None


class PeakHourReportItem(BaseModel):
    day_of_week: int  # ISO: 1 = Monday .. 7 = Sunday
    hour: int  # 0-23 (UTC)
    sessions_count: int


class SessionsReportItem(BaseModel):
    parking_id: str
    parking_name: str | None = None
    city: str | None = None
    total_sessions: int
    completed_sessions: int
    avg_duration_minutes: float | None = None
    min_duration_minutes: int | None = None
    max_duration_minutes: int | None = None


class ReservationsReportItem(BaseModel):
    parking_id: str
    parking_name: str | None = None
    city: str | None = None
    pending: int = 0
    confirmed: int = 0
    cancelled: int = 0
    no_show: int = 0
    completed: int = 0


class UserBehaviourReportItem(BaseModel):
    user_id: str
    user_name: str | None = None
    currency: str | None = None  # amounts are per currency; never summed across currencies
    sessions_count: int
    total_spent: Decimal
    avg_duration_minutes: float | None = None
    reservations_count: int
    cancelled_reservations: int
    cancellation_rate: float  # percentage of the user's reservations that were cancelled


class OccupancyTimelineItem(BaseModel):
    bucket_start: datetime  # UTC start of the hour or day bucket
    active_sessions: int  # sessions overlapping the bucket
    occupancy_rate: float  # 0-100 over the spaces in service, 2 decimals


class ParkingComparisonItem(BaseModel):
    parking_id: str
    parking_name: str | None = None
    city: str | None = None
    currency: str | None = None  # one row per parking and currency
    revenue: Decimal
    sessions_count: int  # sessions in this currency
    occupancy_rate: float  # per parking, repeated on each of its currency rows

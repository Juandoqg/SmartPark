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


class PeakHourItem(BaseModel):
    hour: int
    sessions: int
    completed_sessions: int
    average_duration_minutes: float | None = None


class PeakWeekdayItem(BaseModel):
    weekday: int
    weekday_name: str
    sessions: int
    completed_sessions: int
    average_duration_minutes: float | None = None


class PeakHoursReport(BaseModel):
    total_sessions: int
    average_duration_minutes: float | None = None
    by_hour: list[PeakHourItem]
    by_weekday: list[PeakWeekdayItem]
    peak_hour: PeakHourItem | None = None
    peak_weekday: PeakWeekdayItem | None = None


class SessionReportItem(BaseModel):
    session_id: str
    parking_id: str
    parking_name: str | None = None
    city: str | None = None
    space_id: str | None = None
    vehicle_id: str | None = None
    entry_at: datetime
    exit_at: datetime | None = None
    duration_minutes: int | None = None
    status: str
    total_amount: Decimal | None = None


class SessionsReport(BaseModel):
    total_sessions: int
    active_sessions: int
    completed_sessions: int
    average_duration_minutes: float | None = None
    sessions: list[SessionReportItem]


class ReservationStatusCounts(BaseModel):
    total_reservations: int
    confirmed: int
    cancelled: int
    expired: int
    other: int = 0


class ReservationParkingItem(ReservationStatusCounts):
    parking_id: str
    parking_name: str | None = None
    city: str | None = None


class ReservationsReport(ReservationStatusCounts):
    by_parking: list[ReservationParkingItem]


class ComparisonReportItem(BaseModel):
    parking_id: str
    parking_name: str | None = None
    city: str | None = None
    total_spaces: int
    by_status: dict[str, int]
    occupancy_rate: float
    completed_sessions: int
    average_duration_minutes: float | None = None
    revenue_by_currency: dict[str, Decimal]

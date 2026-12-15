from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import require_manager
from app.dependencies import get_report_service
from app.schemas.report_schema import (
    OccupancyReportItem,
    OccupancyTimelineItem,
    ParkingComparisonItem,
    PeakHourReportItem,
    ReservationsReportItem,
    RevenueReportItem,
    SessionsReportItem,
    UserBehaviourReportItem,
)
from app.services.reportservice.report_errors import ReportError
from app.services.reportservice.report_service import ReportService


router = APIRouter(prefix="/reports", tags=["Reports"], dependencies=[Depends(require_manager)])


@router.get("/occupancy", response_model=list[OccupancyReportItem])
async def occupancy_report(
    parking_id: str | None = None,
    service: ReportService = Depends(get_report_service),
):
    try:
        return await service.occupancy(parking_id=parking_id)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/revenue", response_model=list[RevenueReportItem])
async def revenue_report(
    date_from: datetime = Query(description="Inicio del rango (incluido), ISO 8601"),
    date_to: datetime = Query(description="Fin del rango (excluido), ISO 8601"),
    parking_id: str | None = None,
    service: ReportService = Depends(get_report_service),
):
    try:
        return await service.revenue(date_from, date_to, parking_id=parking_id)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/peak-hours", response_model=list[PeakHourReportItem])
async def peak_hours_report(
    parking_id: str | None = None,
    start: datetime | None = Query(default=None, description="Range start (inclusive), ISO 8601"),
    end: datetime | None = Query(default=None, description="Range end (exclusive), ISO 8601"),
    service: ReportService = Depends(get_report_service),
):
    try:
        return await service.peak_hours(start, end, parking_id=parking_id)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/sessions", response_model=list[SessionsReportItem])
async def sessions_report(
    parking_id: str | None = None,
    start: datetime | None = Query(default=None, description="Range start (inclusive), ISO 8601"),
    end: datetime | None = Query(default=None, description="Range end (exclusive), ISO 8601"),
    service: ReportService = Depends(get_report_service),
):
    try:
        return await service.sessions_summary(start, end, parking_id=parking_id)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/reservations", response_model=list[ReservationsReportItem])
async def reservations_report(
    parking_id: str | None = None,
    start: datetime | None = Query(default=None, description="Range start (inclusive), ISO 8601"),
    end: datetime | None = Query(default=None, description="Range end (exclusive), ISO 8601"),
    service: ReportService = Depends(get_report_service),
):
    try:
        return await service.reservations_summary(start, end, parking_id=parking_id)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/parkings-comparison", response_model=list[ParkingComparisonItem])
async def parkings_comparison_report(
    start: datetime | None = Query(default=None, description="Range start (inclusive), ISO 8601"),
    end: datetime | None = Query(default=None, description="Range end (exclusive), ISO 8601"),
    service: ReportService = Depends(get_report_service),
):
    try:
        return await service.parkings_comparison(start, end)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/users", response_model=list[UserBehaviourReportItem])
async def users_behaviour_report(
    parking_id: str | None = None,
    start: datetime | None = Query(default=None, description="Range start (inclusive), ISO 8601"),
    end: datetime | None = Query(default=None, description="Range end (exclusive), ISO 8601"),
    limit: int = Query(default=20, description="Number of users returned (1-100)"),
    service: ReportService = Depends(get_report_service),
):
    try:
        return await service.users_behaviour(start, end, parking_id=parking_id, limit=limit)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/occupancy-timeline", response_model=list[OccupancyTimelineItem])
async def occupancy_timeline_report(
    parking_id: str | None = None,
    start: datetime | None = Query(default=None, description="Range start (inclusive), ISO 8601; default 24 h before end"),
    end: datetime | None = Query(default=None, description="Range end (exclusive), ISO 8601; default now"),
    bucket: str = Query(default="hour", description="Bucket size: hour or day"),
    service: ReportService = Depends(get_report_service),
):
    try:
        return await service.occupancy_timeline(start, end, parking_id=parking_id, bucket=bucket)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

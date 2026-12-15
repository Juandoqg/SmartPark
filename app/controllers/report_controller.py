from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import require_manager
from app.dependencies import get_report_service
from app.schemas.report_schema import (
    ComparisonReportItem,
    OccupancyReportItem,
    PeakHoursReport,
    ReservationsReport,
    RevenueReportItem,
    SessionsReport,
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


@router.get("/peak-hours", response_model=PeakHoursReport)
async def peak_hours_report(
    parking_id: str | None = None,
    date_from: datetime | None = Query(
        default=None, description="Inicio del rango sobre entry_at (incluido), ISO 8601"
    ),
    date_to: datetime | None = Query(
        default=None, description="Fin del rango sobre entry_at (excluido), ISO 8601"
    ),
    service: ReportService = Depends(get_report_service),
):
    try:
        return await service.peak_hours(parking_id=parking_id, date_from=date_from, date_to=date_to)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/sessions", response_model=SessionsReport)
async def sessions_report(
    parking_id: str | None = None,
    status: str | None = None,
    date_from: datetime | None = Query(
        default=None, description="Inicio del rango sobre entry_at (incluido), ISO 8601"
    ),
    date_to: datetime | None = Query(
        default=None, description="Fin del rango sobre entry_at (excluido), ISO 8601"
    ),
    limit: int = Query(default=100, ge=1, le=500),
    service: ReportService = Depends(get_report_service),
):
    try:
        return await service.sessions(
            parking_id=parking_id,
            status=status,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
        )
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/reservations", response_model=ReservationsReport)
async def reservations_report(
    parking_id: str | None = None,
    date_from: datetime | None = Query(
        default=None, description="Inicio del rango sobre starts_at (incluido), ISO 8601"
    ),
    date_to: datetime | None = Query(
        default=None, description="Fin del rango sobre starts_at (excluido), ISO 8601"
    ),
    service: ReportService = Depends(get_report_service),
):
    try:
        return await service.reservations(parking_id=parking_id, date_from=date_from, date_to=date_to)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/comparison", response_model=list[ComparisonReportItem])
async def comparison_report(
    date_from: datetime = Query(description="Inicio del rango de ingresos (incluido), ISO 8601"),
    date_to: datetime = Query(description="Fin del rango de ingresos (excluido), ISO 8601"),
    parking_id: str | None = None,
    service: ReportService = Depends(get_report_service),
):
    try:
        return await service.comparison(date_from, date_to, parking_id=parking_id)
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

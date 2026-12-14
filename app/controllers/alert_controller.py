from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import require_manager
from app.dependencies import get_alert_service
from app.schemas.alert_schema import ExpiringReservationAlert, LongSessionAlert
from app.services.alertservice.alert_errors import AlertError
from app.services.alertservice.alert_service import AlertService

router = APIRouter(prefix="/alerts", tags=["Alerts"], dependencies=[Depends(require_manager)])


@router.get("/reservations-expiring", response_model=list[ExpiringReservationAlert])
async def reservations_expiring(
    within_minutes: int = Query(default=30, ge=1, le=10080),
    service: AlertService = Depends(get_alert_service),
):
    try:
        return await service.reservations_expiring(within_minutes)
    except AlertError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/long-sessions", response_model=list[LongSessionAlert])
async def long_sessions(
    over_minutes: int = Query(default=240, ge=1, le=100000),
    service: AlertService = Depends(get_alert_service),
):
    try:
        return await service.long_sessions(over_minutes)
    except AlertError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import require_manager
from app.dependencies import get_event_service
from app.schemas.event_schema import EventResponse
from app.services.eventservice.event_errors import EventError
from app.services.eventservice.event_service import EventService

router = APIRouter(prefix="/events", tags=["Events"], dependencies=[Depends(require_manager)])


@router.get("", response_model=list[EventResponse])
async def list_events(
    parking_id: str | None = None,
    event_type: str | None = Query(default=None, alias="type"),
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    service: EventService = Depends(get_event_service),
):
    try:
        return await service.list(parking_id=parking_id, type=event_type, start=start, end=end, limit=limit)
    except EventError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

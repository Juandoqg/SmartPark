from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import get_current_user
from app.dependencies import get_payment_service
from app.schemas.payment_schema import PaymentCreate, PaymentResponse
from app.services.paymentservice.payment_errors import PaymentError
from app.services.paymentservice.payment_service import PaymentService

router = APIRouter(prefix="/sessions/{session_id}/payments", tags=["Payments"])


@router.post("", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
async def register_payment(
    session_id: str,
    data: PaymentCreate,
    service: PaymentService = Depends(get_payment_service),
    user=Depends(get_current_user),
):
    try:
        return await service.register(session_id, data, user)
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("", response_model=list[PaymentResponse])
async def list_payments(
    session_id: str,
    service: PaymentService = Depends(get_payment_service),
    user=Depends(get_current_user),
):
    try:
        return await service.list_for_session(session_id, user)
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

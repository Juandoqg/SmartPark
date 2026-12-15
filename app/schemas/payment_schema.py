from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PaymentCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    method: Literal["cash", "card", "transfer"]
    idempotency_key: str = Field(min_length=8, max_length=128)


class PaymentResponse(BaseModel):
    id: str
    session_id: str
    parking_id: str
    user_id: str
    amount: Decimal
    method: str
    status: str
    idempotency_key: str
    created_at: datetime

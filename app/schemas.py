from pydantic import BaseModel, Field, field_validator
from typing import Optional, Literal
from datetime import datetime
from decimal import Decimal
import re


class OperationCreate(BaseModel):
    operationId: str = Field(..., min_length=1)
    amount: str
    currency: Literal["RUB"]  # По ТЗ поддерживается только RUB
    description: Optional[str] = None

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, v: str):
        # Строгая проверка: числа, опционально точка и до 2 знаков после нее
        if not re.match(r"^\d+(\.\d{1,2})?$", v):
            raise ValueError(
                "Amount must be a positive decimal string with up to 2 decimal places")
        if Decimal(v) <= 0:
            raise ValueError("Amount must be positive")
        return v


class OperationResponse(BaseModel):
    operationId: str
    amount: str
    currency: str
    description: Optional[str]
    status: str
    providerPaymentId: Optional[str]

    # Настройки для автоматического маппинга из базы SQLAlchemy
    class Config:
        from_attributes = True


class EventResponse(BaseModel):
    eventId: int = Field(validation_alias="id")
    type: str
    fromStatus: Optional[str] = Field(None, validation_alias="from_status")
    toStatus: str = Field(..., validation_alias="to_status")
    message: str
    occurredAt: datetime = Field(..., validation_alias="occurred_at")

    class Config:
        from_attributes = True


class ReceiptRequest(BaseModel):
    providerPaymentId: str
    operationId: str
    result: Literal["COMPLETED", "REJECTED"]
    message: str
    occurredAt: datetime

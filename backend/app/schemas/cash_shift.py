from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class CashShiftOpen(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    opening_float: float = Field(..., ge=0, allow_inf_nan=False)


class CashShiftClose(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    counted_cash: float = Field(..., ge=0, allow_inf_nan=False)


class CashShiftOut(BaseModel):
    id: int
    business_id: int
    user_id: int
    opening_float: float
    cash_sales: float
    cash_khata_collections: float = 0.0
    cash_expenses: float
    cash_refunds: float
    expected_cash: float
    counted_cash: Optional[float] = None
    variance: Optional[float] = None
    status: str
    opened_at: datetime
    closed_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

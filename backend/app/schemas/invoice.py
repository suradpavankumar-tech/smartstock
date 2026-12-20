from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Optional, List
from datetime import datetime
from app.models.invoice import PaymentMethodEnum, InvoiceStatusEnum

class InvoiceItemCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    product_id: int
    quantity: float = Field(..., gt=0, allow_inf_nan=False)
    unit_price: float = Field(..., ge=0, allow_inf_nan=False)
    discount_amount: float = Field(0.0, ge=0, allow_inf_nan=False)

class InvoiceCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    customer_id: Optional[int] = None
    customer_name: Optional[str] = None
    customer_phone: Optional[str] = None
    payment_method: PaymentMethodEnum = PaymentMethodEnum.CASH
    discount_amount: float = Field(0.0, ge=0, allow_inf_nan=False)
    promo_code: Optional[str] = Field(None, max_length=50)
    redeem_loyalty_points: float = Field(0.0, ge=0, allow_inf_nan=False)
    paid_amount: Optional[float] = Field(None, ge=0, allow_inf_nan=False)
    notes: Optional[str] = None
    idempotency_key: Optional[str] = None
    items: List[InvoiceItemCreate] = Field(..., min_length=1)

class InvoiceItemOut(BaseModel):
    id: int
    product_id: int
    product_name: str
    unit: str
    quantity: float
    unit_price: float
    unit_cost: float
    discount_amount: float
    tax_rate_percent: float
    tax_amount: float
    total_amount: float

    model_config = ConfigDict(from_attributes=True)

class InvoiceOut(BaseModel):
    id: int
    business_id: int
    invoice_number: str
    customer_id: Optional[int] = None
    customer_name: Optional[str] = None
    customer_phone: Optional[str] = None
    created_by_user_id: Optional[int] = None
    created_by_name: Optional[str] = None
    
    subtotal: float
    discount_amount: float
    tax_amount: float
    cgst_amount: float
    sgst_amount: float
    igst_amount: float
    total_amount: float
    total_cost: float
    paid_amount: Optional[float] = 0.0
    credit_amount: Optional[float] = 0.0
    promo_code: Optional[str] = None
    promo_discount_amount: float = 0.0
    loyalty_points_earned: float = 0.0
    loyalty_points_redeemed: float = 0.0
    loyalty_discount_amount: float = 0.0
    
    payment_method: PaymentMethodEnum
    payment_status: str
    status: InvoiceStatusEnum
    notes: Optional[str] = None
    created_at: datetime
    items: List[InvoiceItemOut] = []

    model_config = ConfigDict(from_attributes=True)

class InvoiceCancelRequest(BaseModel):
    reason: str = Field(..., min_length=3)

class SalesReturnItemCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    product_id: int
    quantity: float = Field(..., gt=0, allow_inf_nan=False)
    restock_inventory: str = "YES"

class SalesReturnCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    invoice_id: int
    reason: str = Field(..., min_length=3)
    notes: Optional[str] = None
    idempotency_key: Optional[str] = Field(None, max_length=120)
    items: List[SalesReturnItemCreate] = Field(..., min_length=1)

    @field_validator("idempotency_key", mode="before")
    @classmethod
    def _clean_idempotency_key(cls, v):
        if isinstance(v, str):
            stripped = v.strip()
            return stripped or None
        return v

class SalesReturnOut(BaseModel):
    id: int
    business_id: int
    invoice_id: int
    return_number: str
    idempotency_key: Optional[str] = None
    refund_amount: float
    reason: str
    notes: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

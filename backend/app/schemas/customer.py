from pydantic import BaseModel, ConfigDict, Field, EmailStr, field_validator
from typing import List, Optional
from datetime import datetime

class CustomerCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    name: str = Field(..., min_length=2)
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    address: Optional[str] = None
    gstin: Optional[str] = None

    @field_validator("email", mode="before")
    @classmethod
    def empty_email_to_none(cls, v):
        if isinstance(v, str) and not v.strip():
            return None
        return v

class CustomerUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    address: Optional[str] = None
    gstin: Optional[str] = None

    @field_validator("email", mode="before")
    @classmethod
    def empty_email_to_none(cls, v):
        if isinstance(v, str) and not v.strip():
            return None
        return v

class KhataAllocationInput(BaseModel):
    invoice_id: int
    amount: float = Field(..., gt=0, allow_inf_nan=False)

class KhataPayment(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    amount: float = Field(..., gt=0, allow_inf_nan=False)
    payment_method: str = "CASH"
    note: Optional[str] = None
    invoice_id: Optional[int] = None
    allocations: Optional[List[KhataAllocationInput]] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=120)

class KhataPaymentReverseRequest(BaseModel):
    reason: Optional[str] = Field(default="Payment reversed by reviewer", max_length=255)

class CustomerPaymentAllocationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    payment_id: int
    invoice_id: int
    invoice_number: Optional[str] = None
    allocated_amount: float
    created_at: datetime

class CustomerPaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    customer_id: int
    amount: float
    payment_method: str
    reference_note: Optional[str] = None
    idempotency_key: Optional[str] = None
    unallocated_legacy_applied: float = 0.0
    is_reversed: bool = False
    reversed_at: Optional[datetime] = None
    reversed_reason: Optional[str] = None
    created_by_user_id: Optional[int] = None
    created_at: datetime
    allocations: List[CustomerPaymentAllocationOut] = []

class CustomerOut(BaseModel):
    id: int
    business_id: int
    name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    gstin: Optional[str] = None
    outstanding_balance: float
    loyalty_points: float = 0.0
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

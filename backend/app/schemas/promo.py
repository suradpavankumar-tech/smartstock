from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class PromoCodeBase(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    code: str = Field(..., min_length=2, max_length=50)
    description: Optional[str] = Field(None, max_length=255)
    discount_type: Literal["PERCENT", "FIXED"] = "PERCENT"
    discount_value: float = Field(..., gt=0, allow_inf_nan=False)
    min_order_amount: float = Field(0.0, ge=0, allow_inf_nan=False)
    max_discount: Optional[float] = Field(None, ge=0, allow_inf_nan=False)
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    usage_limit: Optional[int] = Field(None, ge=1)
    is_active: bool = True

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        cleaned = str(value).strip().upper()
        if len(cleaned) < 2:
            raise ValueError("Promo code must contain at least 2 non-whitespace characters")
        return cleaned

    @field_validator("discount_type", mode="before")
    @classmethod
    def normalize_discount_type(cls, value: str) -> str:
        return str(value).strip().upper()

    @model_validator(mode="after")
    def validate_bounds(self) -> "PromoCodeBase":
        if self.discount_type == "PERCENT" and self.discount_value > 100:
            raise ValueError("Percentage discount cannot exceed 100%")
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise ValueError("valid_until must be on or after valid_from")
        return self


class PromoCodeCreate(PromoCodeBase):
    pass


class PromoCodeUpdate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    code: Optional[str] = Field(None, min_length=2, max_length=50)
    description: Optional[str] = Field(None, max_length=255)
    discount_type: Optional[Literal["PERCENT", "FIXED"]] = None
    discount_value: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    min_order_amount: Optional[float] = Field(None, ge=0, allow_inf_nan=False)
    max_discount: Optional[float] = Field(None, ge=0, allow_inf_nan=False)
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    usage_limit: Optional[int] = Field(None, ge=1)
    is_active: Optional[bool] = None

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = str(value).strip().upper()
        if len(cleaned) < 2:
            raise ValueError("Promo code must contain at least 2 non-whitespace characters")
        return cleaned

    @field_validator("discount_type", mode="before")
    @classmethod
    def normalize_discount_type(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return str(value).strip().upper()


class PromoCodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    code: str
    description: Optional[str] = None
    discount_type: str
    discount_value: float
    min_order_amount: float = 0.0
    max_discount: Optional[float] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    usage_limit: Optional[int] = None
    times_used: int = 0
    is_active: bool = True
    created_at: datetime


class PromoValidateRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    code: str = Field(..., min_length=1, max_length=50)
    order_amount: float = Field(..., ge=0, allow_inf_nan=False)


class PromoValidateResponse(BaseModel):
    valid: bool
    code: str
    discount_type: str
    discount_value: float
    discount_amount: float
    final_amount: float
    message: str

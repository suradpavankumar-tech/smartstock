from pydantic import ConfigDict
from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Optional, List
from datetime import datetime
from app.models.business import RoleEnum, TaxModeEnum
from app.schemas.auth import validate_password_policy

class BusinessCreate(BaseModel):
    name: str
    legal_name: Optional[str] = None
    gstin: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    address_line: Optional[str] = None
    city: str = "Haveri"
    district: str = "Haveri"
    state: str = "Karnataka"
    pincode: str = "581110"
    currency: str = "INR"
    timezone: str = "Asia/Kolkata"
    locale: str = "kn-IN"
    tax_mode: TaxModeEnum = TaxModeEnum.REGULAR_GST
    upi_vpa: Optional[str] = None

class BusinessUpdate(BaseModel):
    name: Optional[str] = None
    legal_name: Optional[str] = None
    gstin: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    address_line: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    currency: Optional[str] = None
    timezone: Optional[str] = None
    locale: Optional[str] = None
    tax_mode: Optional[TaxModeEnum] = None
    upi_vpa: Optional[str] = None

class BusinessOut(BaseModel):
    id: int
    name: str
    legal_name: Optional[str] = None
    gstin: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address_line: Optional[str] = None
    city: str
    district: str
    state: str
    pincode: str
    currency: str
    timezone: str
    locale: str
    tax_mode: TaxModeEnum = TaxModeEnum.REGULAR_GST
    upi_vpa: Optional[str] = None
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class StaffInvite(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2)
    phone: Optional[str] = None
    role: RoleEnum = RoleEnum.CASHIER

class StaffInvitationOut(BaseModel):
    id: int
    business_id: int
    email: str
    full_name: str
    phone: Optional[str] = None
    role: RoleEnum
    status: str
    expires_at: datetime
    created_at: datetime
    invite_token: Optional[str] = None
    invite_url: Optional[str] = None
    message: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class StaffUpdate(BaseModel):
    role: Optional[RoleEnum] = None
    is_active: Optional[bool] = None

class StaffPasswordReset(BaseModel):
    new_password: str = Field(..., min_length=8)

    @field_validator("new_password")
    @classmethod
    def check_new_password(cls, v: str) -> str:
        return validate_password_policy(v)

class MembershipOut(BaseModel):
    id: int
    user_id: int
    full_name: str
    email: str
    phone: Optional[str] = None
    role: RoleEnum
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

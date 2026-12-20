from pydantic import ConfigDict
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Optional, List
from app.models.business import RoleEnum


def validate_password_policy(v: str) -> str:
    if len(v) < 8:
        raise ValueError("Password must be at least 8 characters long")
    if len(v.encode("utf-8")) > 72:
        raise ValueError("Password must not exceed 72 UTF-8 bytes")
    return v


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: int
    business_id: Optional[int] = None
    role: Optional[RoleEnum] = None
    business_name: Optional[str] = None

class TokenPayload(BaseModel):
    sub: Optional[str] = None  # user_id as string
    business_id: Optional[int] = None
    role: Optional[str] = None
    tv: Optional[int] = None
    exp: Optional[int] = None

class UserRegister(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8)
    full_name: str = Field(..., min_length=2)
    phone: Optional[str] = None
    business_name: str = Field(..., min_length=2)
    gstin: Optional[str] = None
    city: str = "Haveri"
    district: str = "Haveri"
    state: str = "Karnataka"

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password_policy(v)

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class SwitchBusinessRequest(BaseModel):
    business_id: int

class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8)

    @field_validator("new_password")
    @classmethod
    def check_new_password(cls, v: str) -> str:
        return validate_password_policy(v)

class ChangePasswordResponse(BaseModel):
    message: str
    access_token: str
    token_type: str = "bearer"

class InvitationPreviewOut(BaseModel):
    business_name: str
    role: RoleEnum
    masked_email: str
    full_name: str
    status: str
    expires_at: datetime

class InvitationAcceptRequest(BaseModel):
    token: str = Field(..., min_length=16)
    full_name: Optional[str] = None
    password: Optional[str] = Field(default=None, min_length=8)

    @field_validator("password")
    @classmethod
    def check_optional_password(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return validate_password_policy(v)

class UserOut(BaseModel):
    id: int
    email: str
    full_name: str
    phone: Optional[str] = None
    is_active: bool
    is_superuser: bool

    model_config = ConfigDict(from_attributes=True)

class BusinessSummary(BaseModel):
    id: int
    name: str
    role: RoleEnum
    city: str
    district: str
    gstin: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class AuthStatus(BaseModel):
    user: UserOut
    current_business: Optional[BusinessSummary] = None
    businesses: List[BusinessSummary] = []

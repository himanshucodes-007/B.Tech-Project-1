from datetime import date, datetime
import uuid
from pydantic import BaseModel, EmailStr, Field


class UserRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=255)
    birth_date: date | None = None
    sex_at_birth: str | None = Field(default=None, max_length=32)


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class UserUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    birth_date: date | None = None
    sex_at_birth: str | None = Field(default=None, max_length=32)


class UserProfile(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    birth_date: date | None = None
    sex_at_birth: str | None = None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class AuthTokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserProfile


class AuditLogItem(BaseModel):
    id: uuid.UUID
    action: str
    resource_type: str
    resource_id: str | None = None
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}

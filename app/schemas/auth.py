from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field

from app.config import get_settings


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: str
    created_at: datetime
    email_verified: bool

    @computed_field
    @property
    def email_alerts_available(self) -> bool:
        return get_settings().email_enabled


class VerifyEmail(BaseModel):
    token: str = Field(min_length=1, max_length=2048)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"

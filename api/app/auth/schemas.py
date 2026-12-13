"""Request and response bodies for /auth."""

import uuid
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator


class _HasEmail(BaseModel):
    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def _normalise(cls, value: Any) -> Any:
        # One canonical form, so "Maya@Example.edu" and "maya@example.edu" are the same
        # account and share the same rate-limit bucket.
        return value.strip().lower() if isinstance(value, str) else value


class RequestCodeIn(_HasEmail):
    pass


class VerifyIn(_HasEmail):
    code: str = Field(pattern=r"^\d{6}$")


class MessageOut(BaseModel):
    detail: str


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105  (OAuth token type, not a secret)
    expires_in: int  # seconds, so the web app knows when to refresh


class MeOut(BaseModel):
    id: uuid.UUID
    email: str

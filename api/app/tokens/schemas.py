"""Request and response bodies for /tokens."""

import uuid
from datetime import datetime

from pydantic import BaseModel, field_validator

MAX_NAME_CHARS = 60


class TokenCreate(BaseModel):
    name: str  # so the student can tell tokens apart, e.g. "Claude Desktop on my laptop"

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = " ".join(value.split())  # collapse whitespace
        if not 1 <= len(value) <= MAX_NAME_CHARS:
            raise ValueError(f"name must be 1 to {MAX_NAME_CHARS} characters")
        return value


class TokenOut(BaseModel):
    id: uuid.UUID
    name: str
    prefix: str  # first characters only; the full token is never shown again
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None


class TokenCreated(TokenOut):
    token: str  # returned exactly once, at creation


class TokenPage(BaseModel):
    items: list[TokenOut]
    next_cursor: str | None

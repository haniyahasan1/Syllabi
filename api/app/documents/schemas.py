"""Request and response bodies for /documents."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.limits import MAX_UPLOAD_BYTES


class CreateDocumentIn(BaseModel):
    course_name: str = Field(min_length=1, max_length=200)
    filename: str = Field(min_length=5, max_length=255)  # shown on the card; never a storage path
    # What the browser says the file is. S3 enforces the size for real (presigned policy)
    # and the worker checks the actual bytes, so these are early, friendly rejections.
    size_bytes: int = Field(gt=0, le=MAX_UPLOAD_BYTES)
    content_type: Literal["application/pdf"]

    @field_validator("course_name", "filename", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("filename")
    @classmethod
    def _must_be_pdf(cls, value: str) -> str:
        if not value.lower().endswith(".pdf"):
            raise ValueError("only .pdf files can be uploaded")
        return value


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    course_name: str
    filename: str
    status: Literal["processing", "ready", "failed"]
    failure_reason: str | None
    page_count: int | None
    extraction_status: Literal["pending", "queued", "running", "done", "failed"]
    extraction_error: str | None
    created_at: datetime


class PresignedUpload(BaseModel):
    """The browser POSTs the file to `url` as multipart form data with these `fields`."""

    url: str
    fields: dict[str, str]
    expires_in: int


class CreateDocumentOut(BaseModel):
    document: DocumentOut
    upload: PresignedUpload


class DocumentPage(BaseModel):
    items: list[DocumentOut]
    next_cursor: str | None  # pass back as ?cursor= for the next page; null on the last page


class PdfLink(BaseModel):
    url: str
    expires_in: int  # seconds

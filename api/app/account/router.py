"""/me: download all your data as JSON, or delete your account and everything in it."""

import logging
from collections import defaultdict
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse
from mypy_boto3_s3 import S3Client
from mypy_boto3_s3.type_defs import ObjectIdentifierTypeDef
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth.router import REFRESH_COOKIE
from app.config import get_settings
from app.db import get_db
from app.deps import CurrentUserId, RateLimiterDep, S3Dep, UserDbDep
from app.models import Chunk, Deadline, Document, LoginCode, User
from app.ratelimit import enforce
from app.ratelimit.rules import EXPORT_PER_USER

logger = logging.getLogger("syllabi.account")

router = APIRouter(prefix="/me", tags=["account"])

# The users table has no row-level security (it has no owner column of its own), so it is
# read and deleted with the regular session, always filtered by the signed-in user's id.
AdminDbDep = Annotated[Session, Depends(get_db)]


def _user(db: Session, user_id: Any) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not found")
    return user


@router.get("/export")
def export_data(
    user_id: CurrentUserId, db: UserDbDep, admin_db: AdminDbDep, limiter: RateLimiterDep
) -> JSONResponse:
    """Everything stored about the student. Three queries, grouped in one pass: O(rows)."""
    enforce(limiter, EXPORT_PER_USER, str(user_id))
    user = _user(admin_db, user_id)

    docs = db.scalars(
        select(Document).where(Document.user_id == user_id).order_by(Document.created_at)
    ).all()
    chunks: defaultdict[Any, list[dict[str, Any]]] = defaultdict(list)
    for document_id, page, text in db.execute(
        select(Chunk.document_id, Chunk.page, Chunk.text)  # vectors left out: derived, huge
        .where(Chunk.user_id == user_id)
        .order_by(Chunk.document_id, Chunk.chunk_index)
    ):
        chunks[document_id].append({"page": page, "text": text})
    deadlines: defaultdict[Any, list[dict[str, Any]]] = defaultdict(list)
    for d in db.scalars(
        select(Deadline).where(Deadline.user_id == user_id).order_by(Deadline.due_date)
    ):
        deadlines[d.document_id].append(
            {
                "title": d.title,
                "due_date": d.due_date.isoformat(),
                "weight_percent": None if d.weight_percent is None else float(d.weight_percent),
                "page": d.page,
                "confidence": d.confidence,
                "status": d.status,
            }
        )

    data = {
        "exported_at": datetime.now(UTC).isoformat(),
        "account": {"email": user.email, "created_at": user.created_at.isoformat()},
        "documents": [
            {
                "id": str(doc.id),
                "course_name": doc.course_name,
                "filename": doc.filename,
                "status": doc.status,
                "page_count": doc.page_count,
                "created_at": doc.created_at.isoformat(),
                "chunks": chunks[doc.id],
                "deadlines": deadlines[doc.id],
            }
            for doc in docs
        ],
    }
    return JSONResponse(
        data, headers={"Content-Disposition": 'attachment; filename="syllabi-data.json"'}
    )


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    user_id: CurrentUserId, admin_db: AdminDbDep, s3: S3Dep, response: Response
) -> None:
    """Delete the account now. The database goes first, in one transaction: deleting the
    user cascades to refresh tokens, documents, chunks, vectors and deadlines."""
    user = _user(admin_db, user_id)
    admin_db.execute(delete(LoginCode).where(LoginCode.email == user.email))
    admin_db.execute(delete(User).where(User.id == user_id))
    admin_db.commit()
    response.delete_cookie(REFRESH_COOKIE)
    # Cached answers and rate-limit buckets are keyed by hashes and expire by themselves
    # (10 minutes and 1 day at most), so nothing personal outlives the 24-hour promise.
    _delete_files(s3, f"users/{user_id}/")
    logger.info("account deleted")


def _delete_files(s3: S3Client, prefix: str) -> None:
    """Delete every object under the user's prefix: one list + one batch delete per 1000
    files, O(files). Failures are logged for cleanup rather than failing the request,
    because the account itself is already gone."""
    bucket = get_settings().s3_bucket
    try:
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
            keys: list[ObjectIdentifierTypeDef] = [
                {"Key": obj["Key"]} for obj in page.get("Contents", [])
            ]
            if keys:
                s3.delete_objects(Bucket=bucket, Delete={"Objects": keys, "Quiet": True})
    except Exception:
        logger.exception("could not delete account files from S3")

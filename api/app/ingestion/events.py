"""S3 object keys for uploads, and parsing S3 "object created" events back into ids.

Building and parsing the key live side by side so the format can't drift apart.
"""

import logging
import re
import uuid
from collections.abc import Mapping
from typing import Any
from urllib.parse import unquote_plus

logger = logging.getLogger("syllabi.ingestion")

# Strict pattern: only keys the API itself generated are ever processed.
_KEY_RE = re.compile(r"^users/(?P<user>[0-9a-f-]{36})/documents/(?P<doc>[0-9a-f-]{36})\.pdf$")


def upload_key(user_id: uuid.UUID, document_id: uuid.UUID) -> str:
    # Built only from ids: the user's filename never becomes part of a storage path.
    return f"users/{user_id}/documents/{document_id}.pdf"


def document_ids_from_event(event: Mapping[str, Any]) -> list[tuple[uuid.UUID, uuid.UUID]]:
    """Return (user_id, document_id) for each new upload in an S3 event. O(records)."""
    found: list[tuple[uuid.UUID, uuid.UUID]] = []
    for record in event.get("Records", []):  # S3 test events have no Records: ignored
        if not str(record.get("eventName", "")).startswith("ObjectCreated"):
            continue
        key = unquote_plus(record["s3"]["object"]["key"])  # S3 URL-encodes keys in events
        match = _KEY_RE.match(key)
        if match is None:
            logger.warning("ignored S3 event for an unexpected key")
            continue
        try:
            found.append((uuid.UUID(match["user"]), uuid.UUID(match["doc"])))
        except ValueError:
            logger.warning("ignored S3 event with malformed ids")
    return found

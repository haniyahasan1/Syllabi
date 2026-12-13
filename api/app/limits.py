"""Upload limits from the spec. Shared by the API (first check) and the worker (final check)."""

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_PAGES = 50
MAX_DOCUMENTS_PER_USER = 20

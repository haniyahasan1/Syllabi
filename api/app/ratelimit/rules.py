"""Limits from the spec's rate-limiting table."""

from app.ratelimit.base import Rule

# Sign-in code requests: 5 per email per 15 minutes stops flooding one inbox...
SIGNIN_CODE_PER_EMAIL = Rule(name="signin-email", capacity=5, window_seconds=15 * 60)
# ...and 20 per IP per hour stops one client spraying codes at many addresses.
SIGNIN_CODE_PER_IP = Rule(name="signin-ip", capacity=20, window_seconds=60 * 60)

# Code verification (5 attempts per code) is enforced in the database, on the code row itself.

# Uploads: 10 per user per day caps storage and embedding cost.
UPLOADS_PER_USER = Rule(name="upload", capacity=10, window_seconds=24 * 60 * 60)

# Questions: 30 per user per hour caps AI cost (each one = 1 embedding + 1 model call).
ASK_PER_USER = Rule(name="ask", capacity=30, window_seconds=60 * 60)

# Manual extraction re-runs: 3 per document per day (the automatic run on upload is free).
# Keyed by user + document, the most expensive AI call in the app.
EXTRACT_RERUNS_PER_DOCUMENT = Rule(name="extract", capacity=3, window_seconds=24 * 60 * 60)

# Full data download: 5 per user per hour (it reads every row the user owns).
EXPORT_PER_USER = Rule(name="export", capacity=5, window_seconds=60 * 60)

# Personal access tokens: 20 created per user per day (on top of a cap of 10 active ones),
# leaving room to revoke and re-create while setting up a client.
TOKENS_CREATED_PER_USER = Rule(name="token-create", capacity=20, window_seconds=24 * 60 * 60)

# MCP deadline reads: 120 per user per hour. Cheap queries, but an MCP client is a program
# that can loop; this stops a runaway client. MCP search uses ASK_PER_USER, shared with /ask.
MCP_READS_PER_USER = Rule(name="mcp-read", capacity=120, window_seconds=60 * 60)

"""Limits from the spec's rate-limiting table. Later milestones add ask and extract."""

from app.ratelimit.base import Rule

# Sign-in code requests: 5 per email per 15 minutes stops flooding one inbox...
SIGNIN_CODE_PER_EMAIL = Rule(name="signin-email", capacity=5, window_seconds=15 * 60)
# ...and 20 per IP per hour stops one client spraying codes at many addresses.
SIGNIN_CODE_PER_IP = Rule(name="signin-ip", capacity=20, window_seconds=60 * 60)

# Code verification (5 attempts per code) is enforced in the database, on the code row itself.

# Uploads: 10 per user per day caps storage and embedding cost.
UPLOADS_PER_USER = Rule(name="upload", capacity=10, window_seconds=24 * 60 * 60)

"""Sign-in codes, access tokens (JWT) and refresh tokens."""

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt

from app.config import Settings

_JWT_ALGORITHM = "HS256"


# --- one-time sign-in codes ---


def generate_login_code() -> str:
    # `secrets` is a CSPRNG: codes can't be predicted from earlier ones (unlike `random`).
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_login_code(email: str, code: str, settings: Settings) -> str:
    """HMAC, not a plain hash: there are only 10^6 codes, so a plain SHA-256 could be reversed
    by trying them all if the database leaked. Without the server secret that's impossible.
    Including the email binds the code to one address."""
    key = settings.jwt_secret.get_secret_value().encode()
    message = f"login-code|{email}|{code}".encode()  # prefix separates this use of the key
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def hashes_match(a: str, b: str) -> bool:
    # Constant-time comparison: response timing can't reveal how many characters matched.
    return hmac.compare_digest(a, b)


# --- access tokens: short-lived, stateless JWTs ---


def create_access_token(
    user_id: uuid.UUID | str, settings: Settings, now: datetime | None = None
) -> str:
    issued = now or datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "type": "access",
        "iat": issued,
        "exp": issued + timedelta(seconds=settings.access_token_ttl_seconds),
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=_JWT_ALGORITHM)


def decode_access_token(token: str, settings: Settings) -> uuid.UUID:
    """Return the user id, or raise jwt.InvalidTokenError (bad signature, expired, malformed).

    O(1) and no database call: that's why access tokens are short-lived (15 minutes)."""
    claims = jwt.decode(
        token,
        settings.jwt_secret.get_secret_value(),
        algorithms=[_JWT_ALGORITHM],  # pinned: never accept "none" or an attacker-chosen alg
        options={"require": ["exp", "iat", "sub"]},
    )
    if claims.get("type") != "access":
        raise jwt.InvalidTokenError("not an access token")
    try:
        return uuid.UUID(claims["sub"])
    except ValueError as exc:
        raise jwt.InvalidTokenError("bad subject") from exc


# --- refresh tokens: long-lived, random, stored only as a hash ---


def new_refresh_token() -> tuple[str, str]:
    """Return (token for the cookie, hash for the database)."""
    token = secrets.token_urlsafe(32)  # 256 bits of randomness
    return token, hash_refresh_token(token)


def hash_refresh_token(token: str) -> str:
    # A plain SHA-256 is enough here: a 256-bit random token can't be brute-forced.
    return hashlib.sha256(token.encode()).hexdigest()


# --- personal access tokens (MCP server): long-lived, random, stored only as a hash ---

# A label, not a secret: makes tokens recognisable in config files and to secret scanners.
ACCESS_TOKEN_PREFIX = "syl_"  # noqa: S105
_DISPLAY_CHARS = 12  # "syl_" + 8 random characters: enough to tell tokens apart in a list


def new_personal_token() -> tuple[str, str, str]:
    """Return (token shown once to the user, hash for the database, display prefix)."""
    token = ACCESS_TOKEN_PREFIX + secrets.token_urlsafe(32)  # 256 bits of randomness
    return token, hash_refresh_token(token), token[:_DISPLAY_CHARS]

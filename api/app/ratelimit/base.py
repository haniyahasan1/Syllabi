"""Token-bucket rate limiting: shared types and math.

A bucket holds up to `capacity` tokens and refills continuously at capacity / window.
Each request takes one token; an empty bucket means HTTP 429 with Retry-After.
Each bucket's state is two numbers (tokens, last update time), so every check is O(1) time
and O(1) space, however many requests a user has made.
"""

import hashlib
import math
from dataclasses import dataclass
from typing import Protocol

# Tolerates float rounding, so a bucket at 0.9999999999 after an exact refill still counts as 1.
_EPSILON = 1e-9


@dataclass(frozen=True, slots=True)
class Rule:
    name: str  # part of the storage key, e.g. "signin-email"
    capacity: int  # burst size: requests allowed back-to-back from a full bucket
    window_seconds: int  # time for an empty bucket to refill completely

    @property
    def window_ms(self) -> int:
        return self.window_seconds * 1000


@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    retry_after_seconds: int  # 0 when allowed; otherwise seconds until one token is back


class RateLimiter(Protocol):
    def hit(self, rule: Rule, identifier: str) -> Decision:
        """Atomically try to take one token from the bucket for (rule, identifier)."""
        ...


class RateLimitExceeded(Exception):
    """Raised by enforce(); main.py turns it into HTTP 429 + Retry-After."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(f"rate limited; retry after {retry_after_seconds}s")
        self.retry_after_seconds = retry_after_seconds


def bucket_key(rule: Rule, identifier: str) -> str:
    # Hash the identifier so raw emails and IPs never sit in Redis or DynamoDB (privacy rule).
    digest = hashlib.sha256(identifier.encode()).hexdigest()[:32]
    return f"rl:{rule.name}:{digest}"


def take_token(tokens: float, last_ms: int, now_ms: int, rule: Rule) -> tuple[float, Decision]:
    """Refill for the time elapsed since `last_ms`, then try to take one token.

    Returns (tokens left, decision). The Redis Lua script in redis_backend.py does exactly
    the same arithmetic, so both backends behave identically.
    """
    elapsed = max(0, now_ms - last_ms)  # ignore clocks that step backwards
    # Multiply before dividing: elapsed * capacity is an exact integer, which keeps
    # "one refill interval" landing on exactly 1.0 token.
    tokens = min(float(rule.capacity), tokens + elapsed * rule.capacity / rule.window_ms)
    if tokens >= 1 - _EPSILON:
        return max(0.0, tokens - 1), Decision(allowed=True, retry_after_seconds=0)
    wait_ms = (1 - tokens) * rule.window_ms / rule.capacity
    return tokens, Decision(allowed=False, retry_after_seconds=max(1, math.ceil(wait_ms / 1000)))


def enforce(limiter: RateLimiter, rule: Rule, identifier: str) -> None:
    """Take a token or raise RateLimitExceeded. Call before any expensive work."""
    decision = limiter.hit(rule, identifier)
    if not decision.allowed:
        raise RateLimitExceeded(decision.retry_after_seconds)

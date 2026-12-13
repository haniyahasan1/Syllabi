"""Token-bucket rate limiter: the same tests run against both backends (Redis and DynamoDB)."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
import redis

from app.aws import dynamodb_client
from app.config import get_settings
from app.ratelimit import Rule, bucket_key
from app.ratelimit.base import RateLimiter
from app.ratelimit.dynamodb_backend import DynamoDBRateLimiter
from app.ratelimit.redis_backend import RedisRateLimiter


class FakeClock:
    """Controllable time, so refill behaviour is tested without sleeping."""

    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture(params=["redis", "dynamodb"])
def limiter(request: pytest.FixtureRequest, clock: FakeClock) -> RateLimiter:
    settings = get_settings()
    if request.param == "redis":
        return RedisRateLimiter(redis.Redis.from_url(settings.redis_url), clock=clock)
    return DynamoDBRateLimiter(dynamodb_client(), settings.dynamodb_rate_limit_table, clock=clock)


@pytest.fixture
def rule() -> Rule:
    # Unique name per test so buckets never leak between tests (DynamoDB isn't flushed).
    # 5 per 15 minutes = the sign-in-code limit: one token refills every 180 seconds.
    return Rule(name=f"test-{uuid.uuid4().hex}", capacity=5, window_seconds=15 * 60)


def test_allows_capacity_then_denies_with_retry_after(limiter: RateLimiter, rule: Rule) -> None:
    for _ in range(5):
        assert limiter.hit(rule, "user").allowed
    denied = limiter.hit(rule, "user")
    assert not denied.allowed
    assert denied.retry_after_seconds == 180


def test_refills_one_token_per_interval(limiter: RateLimiter, rule: Rule, clock: FakeClock) -> None:
    for _ in range(5):
        limiter.hit(rule, "user")
    clock.advance(179)
    almost = limiter.hit(rule, "user")
    assert not almost.allowed and almost.retry_after_seconds == 1
    clock.advance(1)
    assert limiter.hit(rule, "user").allowed
    assert not limiter.hit(rule, "user").allowed


def test_bucket_never_exceeds_capacity(limiter: RateLimiter, rule: Rule, clock: FakeClock) -> None:
    limiter.hit(rule, "user")
    clock.advance(10 * 3600)  # a long idle period must not bank more than `capacity` tokens
    results = [limiter.hit(rule, "user").allowed for _ in range(6)]
    assert results == [True] * 5 + [False]


def test_identifiers_have_independent_buckets(limiter: RateLimiter, rule: Rule) -> None:
    for _ in range(5):
        limiter.hit(rule, "alice")
    assert not limiter.hit(rule, "alice").allowed
    assert limiter.hit(rule, "bob").allowed


def test_concurrent_hits_never_overspend(limiter: RateLimiter, rule: Rule) -> None:
    # 20 simultaneous requests against 5 tokens: atomic updates must allow exactly 5.
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda _: limiter.hit(rule, "user").allowed, range(20)))
    assert sum(results) == 5


def test_bucket_key_never_contains_the_raw_identifier(rule: Rule) -> None:
    key = bucket_key(rule, "maya@example.edu")
    assert "maya" not in key and "example" not in key

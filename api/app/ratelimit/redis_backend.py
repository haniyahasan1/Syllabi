"""Redis backend (local dev and Kubernetes): one atomic Lua script per check."""

import time
from collections.abc import Callable
from typing import cast

import redis

from app.ratelimit.base import Decision, Rule, bucket_key

# Redis runs a script atomically: no other command runs between the read and the write, so
# concurrent requests can't both spend the same token. One round trip, O(1).
# Same arithmetic as base.take_token(). Denials write nothing (the bucket didn't change),
# which keeps refill timing exact.
_BUCKET_LUA_SCRIPT = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local now = tonumber(ARGV[3])

local state = redis.call('HMGET', key, 'tokens', 'ts')
local tokens = tonumber(state[1])
local last = tonumber(state[2])
if tokens == nil then
  tokens = capacity   -- no key yet means a full bucket
  last = now
end

local elapsed = math.max(0, now - last)
tokens = math.min(capacity, tokens + elapsed * capacity / window_ms)

if tokens >= 1 - 1e-9 then
  tokens = math.max(0, tokens - 1)
  redis.call('HSET', key, 'tokens', string.format('%.17g', tokens), 'ts', tostring(now))
  -- Expire the key once it would have refilled anyway: a missing key equals a full bucket,
  -- so idle users cost no memory.
  local full_in_ms = math.ceil((capacity - tokens) * window_ms / capacity)
  redis.call('PEXPIRE', key, full_in_ms + 1000)
  return {1, 0}
end

local wait_ms = (1 - tokens) * window_ms / capacity
return {0, math.max(1, math.ceil(wait_ms / 1000))}
"""


class RedisRateLimiter:
    def __init__(self, client: redis.Redis, clock: Callable[[], float] = time.time) -> None:
        # register_script sends the script once, then calls it by SHA (EVALSHA).
        self._script = client.register_script(_BUCKET_LUA_SCRIPT)
        # The app passes the time in (rather than Redis TIME) so tests can control the clock.
        self._clock = clock

    def hit(self, rule: Rule, identifier: str) -> Decision:
        now_ms = int(self._clock() * 1000)
        allowed, retry_after = cast(
            list[int],
            self._script(
                keys=[bucket_key(rule, identifier)], args=[rule.capacity, rule.window_ms, now_ms]
            ),
        )
        return Decision(allowed=allowed == 1, retry_after_seconds=int(retry_after))

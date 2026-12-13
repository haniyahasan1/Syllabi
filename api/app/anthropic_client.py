"""One Anthropic SDK client per process, shared by /ask and deadline extraction."""

from functools import lru_cache

import anthropic

from app.config import get_settings


class AnthropicNotConfigured(RuntimeError):
    pass


@lru_cache
def get_anthropic_client() -> anthropic.Anthropic:
    # Cached: the client holds an HTTP connection pool that every call reuses.
    key = get_settings().anthropic_api_key
    if key is None:
        raise AnthropicNotConfigured("ANTHROPIC_API_KEY is not set")
    return anthropic.Anthropic(
        api_key=key.get_secret_value(),
        timeout=120.0,  # extraction turns can take a while; a stuck call still gets cut off
        max_retries=2,  # the SDK retries 429/5xx with backoff before we report "busy"
    )

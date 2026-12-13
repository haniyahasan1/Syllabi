"""Text -> vector embeddings: Voyage AI in production, a deterministic fake for tests."""

import contextlib
import hashlib
import math
import re
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Any, Protocol

import httpx2 as httpx

from app.config import get_settings

EMBEDDING_DIMENSIONS = 1024
VOYAGE_URL = "https://api.voyageai.com/v1/embeddings"


class EmbeddingError(Exception):
    """The provider couldn't produce embeddings (after retries, or the request was invalid)."""


class Embedder(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed chunks of a document. One call = one provider request."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Embed a search question (Milestone 3). Voyage tunes vectors differently for queries."""
        ...


def embed_in_batches(
    embedder: Embedder, texts: list[str], batch_size: int = 64
) -> list[list[float]]:
    """O(n) texts in ceil(n / batch_size) requests, instead of one request per chunk."""
    vectors: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        vectors.extend(embedder.embed_documents(texts[start : start + batch_size]))
    if len(vectors) != len(texts) or any(len(v) != EMBEDDING_DIMENSIONS for v in vectors):
        raise EmbeddingError("provider returned the wrong number or size of vectors")
    return vectors


class FakeEmbedder:
    """Offline stand-in: hashes each word into one of 1024 slots, then normalises.

    Texts that share words get similar vectors, so retrieval tests still behave sensibly,
    with no network, no cost, and identical results on every run.
    """

    def __init__(self) -> None:
        self.batch_sizes: list[int] = []  # one entry per call, so tests can count requests

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.batch_sizes.append(len(texts))
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    @staticmethod
    def _vector(text: str) -> list[float]:
        vector = [0.0] * EMBEDDING_DIMENSIONS
        for word in re.findall(r"\w+", text.lower()):  # O(len(text))
            slot = int.from_bytes(hashlib.blake2b(word.encode(), digest_size=4).digest())
            vector[slot % EMBEDDING_DIMENSIONS] += 1.0
        norm = math.sqrt(sum(x * x for x in vector)) or 1.0
        return [x / norm for x in vector]


class VoyageEmbedder:
    """Calls Voyage's embeddings API with retries.

    Retries only what can succeed later: HTTP 429 (rate limited), 5xx and network errors.
    Other 4xx errors (bad key, bad request) fail immediately.
    """

    MAX_ATTEMPTS = 5

    def __init__(
        self,
        api_key: str,
        model: str,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._client = client or httpx.Client(timeout=30.0)
        self._sleep = sleep

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, "document")

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "query")[0]

    def _embed(self, texts: list[str], input_type: str) -> list[list[float]]:
        payload = {
            "input": texts,
            "model": self._model,
            "input_type": input_type,
            "output_dimension": EMBEDDING_DIMENSIONS,
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        for attempt in range(self.MAX_ATTEMPTS):
            response: httpx.Response | None = None
            # Timeouts and connection resets leave response as None and fall through to retry.
            with contextlib.suppress(httpx.TransportError):
                response = self._client.post(VOYAGE_URL, json=payload, headers=headers)
            if response is not None:
                if response.status_code == 200:
                    return self._parse(response.json(), len(texts))
                if response.status_code != 429 and response.status_code < 500:
                    # Status code only: provider error bodies could echo our input text.
                    raise EmbeddingError(
                        f"Voyage rejected the request (HTTP {response.status_code})"
                    )
            if attempt < self.MAX_ATTEMPTS - 1:
                self._sleep(self._backoff(response, attempt))
        raise EmbeddingError("Voyage is unavailable; gave up after retries")

    @staticmethod
    def _backoff(response: httpx.Response | None, attempt: int) -> float:
        # Prefer the server's Retry-After; otherwise exponential backoff: 1, 2, 4, 8 seconds.
        header = response.headers.get("retry-after") if response is not None else None
        if header:
            try:
                return min(float(header), 60.0)
            except ValueError:
                pass
        return min(2.0**attempt, 30.0)

    @staticmethod
    def _parse(body: dict[str, Any], expected: int) -> list[list[float]]:
        items = sorted(body["data"], key=lambda item: item["index"])  # restore input order
        if len(items) != expected:
            raise EmbeddingError("Voyage returned the wrong number of embeddings")
        return [item["embedding"] for item in items]


@lru_cache
def get_embedder() -> Embedder:
    s = get_settings()
    if s.embedding_backend == "fake":
        return FakeEmbedder()
    if s.voyage_api_key is None:
        raise RuntimeError("VOYAGE_API_KEY is not set (or set EMBEDDING_BACKEND=fake)")
    return VoyageEmbedder(s.voyage_api_key.get_secret_value(), s.voyage_model)

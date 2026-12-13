"""Embedders: the offline fake, the Voyage HTTP client (with a mocked transport), batching."""

import json

import httpx2 as httpx
import pytest

from app.embeddings import (
    EMBEDDING_DIMENSIONS,
    EmbeddingError,
    FakeEmbedder,
    VoyageEmbedder,
    embed_in_batches,
)


def test_fake_embedder_is_deterministic_and_normalised() -> None:
    fake = FakeEmbedder()
    a, b = fake.embed_documents(["midterm exam", "midterm exam"])
    assert a == b and len(a) == EMBEDDING_DIMENSIONS
    assert abs(sum(x * x for x in a) - 1.0) < 1e-9


def test_embed_in_batches_sends_at_most_64_per_call() -> None:
    fake = FakeEmbedder()
    vectors = embed_in_batches(fake, [f"chunk {i}" for i in range(130)], batch_size=64)
    assert fake.batch_sizes == [64, 64, 2]
    assert len(vectors) == 130


def _voyage(handler: httpx.MockTransport, sleeps: list[float]) -> VoyageEmbedder:
    return VoyageEmbedder(
        api_key="pa-test",
        model="voyage-test",
        client=httpx.Client(transport=handler),
        sleep=sleeps.append,  # record backoff delays instead of actually sleeping
    )


def _ok(request: httpx.Request) -> httpx.Response:
    texts = json.loads(request.content)["input"]
    # Voyage may return items in any order; the client must sort them by "index".
    data = [{"index": i, "embedding": [float(i)] * EMBEDDING_DIMENSIONS} for i in range(len(texts))]
    return httpx.Response(200, json={"data": list(reversed(data)), "usage": {"total_tokens": 7}})


def test_voyage_request_shape_and_result_order() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _ok(request)

    vectors = _voyage(httpx.MockTransport(handler), []).embed_documents(["a", "b"])
    body = json.loads(seen[0].content)
    assert seen[0].headers["authorization"] == "Bearer pa-test"
    assert body == {
        "input": ["a", "b"],
        "model": "voyage-test",
        "input_type": "document",
        "output_dimension": EMBEDDING_DIMENSIONS,
    }
    assert [v[0] for v in vectors] == [0.0, 1.0]


def test_voyage_query_uses_query_input_type() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return _ok(request)

    _voyage(httpx.MockTransport(handler), []).embed_query("when is the test?")
    assert seen[0]["input_type"] == "query"


def test_voyage_retries_rate_limits_using_retry_after() -> None:
    responses = iter([httpx.Response(429, headers={"retry-after": "3"}), None])
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return next(responses) or _ok(request)

    vectors = _voyage(httpx.MockTransport(handler), sleeps).embed_documents(["a"])
    assert sleeps == [3.0] and len(vectors) == 1


def test_voyage_gives_up_after_repeated_failures() -> None:
    sleeps: list[float] = []
    transport = httpx.MockTransport(lambda _: httpx.Response(503))
    with pytest.raises(EmbeddingError):
        _voyage(transport, sleeps).embed_documents(["a"])
    assert len(sleeps) == 4  # 5 attempts, 4 waits in between


def test_voyage_client_errors_are_not_retried() -> None:
    sleeps: list[float] = []
    transport = httpx.MockTransport(lambda _: httpx.Response(401, json={"detail": "bad key"}))
    with pytest.raises(EmbeddingError):
        _voyage(transport, sleeps).embed_documents(["a"])
    assert sleeps == []

"""The worker's liveness signal: a file it touches after every poll (Kubernetes probe)."""

import os
import time
from pathlib import Path
from typing import Any

import pytest

from app.ingestion.worker import beat, run_forever


def test_beat_creates_and_refreshes_the_file(tmp_path: Path) -> None:
    path = tmp_path / "heartbeat"
    beat(path)
    assert path.exists()
    os.utime(path, (0, 0))  # pretend it's ancient
    beat(path)
    assert time.time() - path.stat().st_mtime < 5


def test_loop_beats_before_the_first_poll(tmp_path: Path) -> None:
    """Ready as soon as the queue is found, not after the first 20-second long poll."""
    path = tmp_path / "heartbeat"
    seen: list[bool] = []

    class Stop(BaseException):
        pass

    def poll() -> None:
        seen.append(path.exists())
        raise Stop

    with pytest.raises(Stop):
        run_forever(poll, heartbeat=path, sleep=lambda _s: None)
    assert seen == [True]


def test_loop_beats_after_each_poll_even_when_a_poll_fails(tmp_path: Path) -> None:
    path = tmp_path / "heartbeat"
    calls: list[str] = []

    class Stop(BaseException):  # not Exception: the loop deliberately survives those
        pass

    def poll() -> Any:
        calls.append("poll")
        if len(calls) == 1:
            raise RuntimeError("SQS hiccup")  # the loop survives this and still beats
        if len(calls) == 3:
            raise Stop
        return 0

    with pytest.raises(Stop):
        run_forever(poll, heartbeat=path, sleep=lambda _s: None)
    assert calls == ["poll", "poll", "poll"]
    assert path.exists()


def test_worker_waits_for_its_queue_instead_of_crashing() -> None:
    """In a cluster the worker can start before LocalStack/SQS has created the queue."""
    from botocore.exceptions import ClientError, EndpointConnectionError

    from app.ingestion.worker import wait_for_queue

    attempts: list[int] = []

    class Sqs:
        def get_queue_url(self, QueueName: str) -> dict[str, str]:  # noqa: N803 (boto3's name)
            attempts.append(1)
            if len(attempts) == 1:
                raise EndpointConnectionError(endpoint_url="http://localstack:4566")
            if len(attempts) == 2:
                raise ClientError({"Error": {"Code": "QueueDoesNotExist"}}, "GetQueueUrl")
            return {"QueueUrl": f"http://localstack:4566/000000000000/{QueueName}"}

    url = wait_for_queue(Sqs(), "syllabi-ingest", sleep=lambda _s: None)  # type: ignore[arg-type]
    assert url.endswith("/syllabi-ingest")
    assert len(attempts) == 3


def test_worker_gives_up_on_a_queue_that_never_appears() -> None:
    from botocore.exceptions import ClientError

    from app.ingestion.worker import wait_for_queue

    class Sqs:
        def get_queue_url(self, QueueName: str) -> dict[str, str]:  # noqa: N803
            raise ClientError({"Error": {"Code": "QueueDoesNotExist"}}, "GetQueueUrl")

    with pytest.raises(ClientError):
        wait_for_queue(Sqs(), "missing", attempts=3, sleep=lambda _s: None)  # type: ignore[arg-type]

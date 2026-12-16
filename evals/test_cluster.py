"""The cluster eval's logic, offline: a pretend Syllabi server stands in for the cluster."""

import json
import re
from typing import Any

import httpx2 as httpx
import pytest

from cluster import (
    ClusterReport,
    answer_result,
    latest_code,
    rewrite_upload_url,
    run,
    split_questions,
)
from dataset import QUESTIONS, SYLLABI

# --- small pure pieces ---


def test_upload_url_points_at_the_forwarded_port_and_keeps_the_bucket_path() -> None:
    assert (
        rewrite_upload_url(
            "http://syllabi-localstack:4566/syllabi-uploads", "http://localhost:4566"
        )
        == "http://localhost:4566/syllabi-uploads"
    )


def test_latest_code_picks_the_newest_line_for_that_address() -> None:
    outbox = "\n".join(
        [
            json.dumps({"to": "a***@example.edu", "code": "111111"}),
            json.dumps({"to": "b***@example.edu", "code": "222222"}),
            json.dumps({"to": "a***@example.edu", "code": "333333"}),
            "",  # trailing newline, and output from a second pod
        ]
    )
    assert latest_code(outbox, "a***@example.edu") == "333333"
    assert latest_code(outbox, "c***@example.edu") is None


def test_answer_result_reads_citations_and_marks_errors() -> None:
    q = QUESTIONS[0]
    ok = answer_result(
        q,
        200,
        {"found": True, "citations": [{"course_name": q.course, "page": q.pages[0]}]},
    )
    assert ok.found and ok.correct
    busy = answer_result(q, 503, {"detail": "busy"})
    assert busy.error == "HTTP 503" and not busy.correct


def test_questions_are_split_so_no_student_passes_the_hourly_limit() -> None:
    halves = split_questions(QUESTIONS, students=2)
    assert sum(len(h) for h in halves) == len(QUESTIONS)
    assert all(len(h) <= 25 for h in halves)  # 30 per hour, with room for the limit check


# --- the whole flow against a pretend server ---


class PretendSyllabi:
    """Just enough of the API, S3 and the worker for the runner's flow. O(requests)."""

    def __init__(self, *, limit: int = 30, fail_asks: bool = False) -> None:
        self.limit, self.fail_asks = limit, fail_asks
        self.outbox: list[dict[str, str]] = []
        self.docs: dict[str, dict[str, Any]] = {}
        self.asks: dict[str, int] = {}
        self.uploaded: set[str] = set()

    def handle(self, request: httpx.Request) -> httpx.Response:
        path, user = request.url.path, request.headers.get("authorization", "")
        if request.url.port == 4566:  # the S3 upload (presigned POST)
            key = re.search(rb'name="key"\r\n\r\n([^\r]+)', request.content)
            assert key, "the presigned fields must be sent"
            self.uploaded.add(key.group(1).decode())
            return httpx.Response(204)
        if path == "/auth/request-code":
            email = json.loads(request.content)["email"]
            masked = email[0] + "***@" + email.split("@")[1]
            self.outbox.append({"to": masked, "code": str(100000 + len(self.outbox))})
            return httpx.Response(202, json={"detail": "sent"})
        if path == "/auth/verify":
            body = json.loads(request.content)
            return httpx.Response(
                200, json={"access_token": f"tok-{body['email']}", "expires_in": 900}
            )
        if path == "/documents" and request.method == "POST":
            doc_id = f"d{len(self.docs)}"
            body = json.loads(request.content)
            pages = next(len(s.pages) for s in SYLLABI if s.course == body["course_name"])
            self.docs[doc_id] = {
                "id": doc_id,
                "course_name": body["course_name"],
                "status": "ready",  # the pretend worker is instant
                "page_count": pages,
                "extraction_status": "done",
            }
            return httpx.Response(
                201,
                json={
                    "document": self.docs[doc_id],
                    "upload": {
                        "url": "http://syllabi-localstack:4566/syllabi-uploads",
                        "fields": {"key": f"users/u/{doc_id}.pdf", "policy": "p"},
                        "expires_in": 600,
                    },
                },
            )
        if path.startswith("/documents/"):
            return httpx.Response(200, json=self.docs[path.rsplit("/", 1)[1]])
        if path == "/deadlines":
            return httpx.Response(200, json={"items": [], "next_cursor": None})
        if path == "/ask":
            self.asks[user] = self.asks.get(user, 0) + 1
            if self.asks[user] > self.limit:
                return httpx.Response(429, headers={"Retry-After": "120"}, json={"detail": "slow"})
            if self.fail_asks:
                return httpx.Response(503, json={"detail": "busy"})
            return httpx.Response(200, json={"found": False, "citations": []})
        raise AssertionError(f"unexpected request {request.method} {path}")


def run_against(server: PretendSyllabi) -> ClusterReport:
    transport = httpx.MockTransport(server.handle)
    return run(
        api_url="http://localhost:8080",
        s3_url="http://localhost:4566",
        read_outbox=lambda: "\n".join(json.dumps(line) for line in server.outbox),
        transport=transport,
        poll_seconds=0,
    )


def test_a_healthy_cluster_passes() -> None:
    server = PretendSyllabi()
    report = run_against(server)
    assert report.problems() == []
    assert len(server.uploaded) == 2 * len(SYLLABI)  # both students upload every syllabus
    assert len(report.answers) == len(QUESTIONS)
    assert report.rate_limited_after is not None


def test_failed_answers_are_reported() -> None:
    report = run_against(PretendSyllabi(fail_asks=True))
    assert any("questions failed" in p for p in report.problems())


def test_a_missing_rate_limit_is_reported() -> None:
    report = run_against(PretendSyllabi(limit=10_000))
    assert any("rate limit" in p for p in report.problems())


def test_real_models_must_meet_the_citation_threshold() -> None:
    report = run_against(PretendSyllabi())  # the pretend server never finds anything
    report.real_models = True
    assert any("citation accuracy" in p for p in report.problems())


@pytest.mark.parametrize("status", ["failed", "processing"])
def test_documents_that_never_become_ready_are_reported(status: str) -> None:
    server = PretendSyllabi()
    original = server.handle

    def handle(request: httpx.Request) -> httpx.Response:
        response = original(request)
        if request.url.path.startswith("/documents/"):
            return httpx.Response(200, json={**response.json(), "status": status})
        return response

    server.handle = handle  # type: ignore[method-assign]
    report = run(
        api_url="http://localhost:8080",
        s3_url="http://localhost:4566",
        read_outbox=lambda: "\n".join(json.dumps(line) for line in server.outbox),
        transport=httpx.MockTransport(server.handle),
        poll_seconds=0,
        ready_timeout_seconds=0,
    )
    assert any("not ready" in p for p in report.problems())

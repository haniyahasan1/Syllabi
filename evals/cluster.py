"""The evaluation, run against a deployed Syllabi over HTTP (the kind cluster in CI).

run.py calls the app's functions directly. This script goes through the front door
instead, as two students would: sign in with an emailed code, upload every syllabus
(browser-style presigned POST to S3), wait for the worker pods to index them and find
deadlines, ask all 40 questions, then keep asking until the hourly limit answers 429.

So a pass means the image, its config and every service around it work together:
API pods, worker pods, the migrate Job, Postgres + pgvector, Redis and S3/SQS.

The cluster normally runs the offline AI stand-ins (free, no keys in CI), so answer
scores are printed but only *pipeline health* is enforced. With `--real` (the chart
installed with ai.backend=claude) the citation-accuracy threshold applies too.
Extraction recall is not scored here: uploads are dated today, so the app's date check
rightly rejects the eval's 2028 deadlines. run.py scores extraction with a fixed date.

Usage (the cluster's API and S3 port-forwarded to localhost; see deploy/helm/kind-test.sh):
  python evals/cluster.py --api http://localhost:8080 --s3 http://localhost:4566
"""

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx2 as httpx

from dataset import QUESTIONS, SYLLABI, Question
from metrics import (
    CITATION_THRESHOLD,
    AnswerResult,
    CitedPage,
    citation_accuracy,
    not_found_accuracy,
)
from pdfs import make_pdf

# Fictional students on the reserved example.edu domain. Different first letters, so their
# masked outbox addresses ("a***@example.edu") never collide.
STUDENTS = ("alice@example.edu", "bob@example.edu")
HOURLY_ASK_LIMIT = 30  # app/ratelimit/rules.py ASK_PER_USER
LIMIT_PROBE = "When is the final exam?"


# --- small pure pieces (unit-tested in test_cluster.py) ---


def mask(email: str) -> str:
    # Same masking as app/email.py: the outbox never holds a full address.
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}"


def latest_code(outbox: str, masked: str) -> str | None:
    """The newest code sent to `masked`. O(lines in the outbox)."""
    code = None
    for line in outbox.splitlines():
        if line.strip():
            entry = json.loads(line)
            if entry.get("to") == masked:
                code = entry["code"]
    return code


def rewrite_upload_url(url: str, s3_url: str) -> str:
    """The API signs uploads for its in-cluster S3 address; send them to the forwarded port.

    Only scheme and host change. A presigned POST's signature covers its policy, not the
    host, and the path (the bucket, path-style) is kept.
    """
    target = urlsplit(s3_url)
    return urlunsplit(urlsplit(url)._replace(scheme=target.scheme, netloc=target.netloc))


def answer_result(q: Question, status: int, body: dict[str, Any]) -> AnswerResult:
    if status != 200:
        return AnswerResult(q, False, (), error=f"HTTP {status}")
    cited = tuple(CitedPage(c["course_name"], c["page"]) for c in body.get("citations", []))
    return AnswerResult(q, bool(body.get("found")), cited)


def split_questions(questions: Sequence[Question], students: int) -> list[list[Question]]:
    """Round-robin, so each student stays under the hourly limit. O(questions)."""
    return [list(questions[i::students]) for i in range(students)]


# --- the report ---


@dataclass(slots=True)
class DocResult:
    course: str
    status: str
    pages: int | None
    expected_pages: int
    extraction: str
    deadlines: int


@dataclass(slots=True)
class ClusterReport:
    docs: list[DocResult] = field(default_factory=list)
    answers: list[AnswerResult] = field(default_factory=list)
    rate_limited_after: int | None = None  # extra asks accepted before the first 429
    retry_after: str | None = None
    real_models: bool = False
    seconds: float = 0.0

    def problems(self) -> list[str]:
        out = []
        for d in self.docs:
            if d.status != "ready":
                out.append(f"{d.course} is not ready (status {d.status})")
            elif d.pages != d.expected_pages:
                out.append(f"{d.course} has {d.pages} pages, expected {d.expected_pages}")
            elif d.extraction != "done":
                out.append(f"{d.course}: deadline extraction did not finish ({d.extraction})")
        if failed := [a for a in self.answers if a.error]:
            out.append(f"{len(failed)} questions failed ({failed[0].error})")
        if self.rate_limited_after is None:
            out.append("the hourly rate limit never answered 429")
        elif not self.retry_after:
            out.append("the 429 response had no Retry-After header")
        if self.real_models and citation_accuracy(self.answers).value < CITATION_THRESHOLD:
            out.append(
                f"citation accuracy {citation_accuracy(self.answers)} is below "
                f"{CITATION_THRESHOLD:.0%}"
            )
        return out

    def markdown(self) -> str:
        lines = [
            "# Syllabi on Kubernetes: cluster evaluation",
            f"AI: {'real models' if self.real_models else 'offline stand-ins'}. "
            f"Took {self.seconds:.0f} s.",
            "",
            "| Course | Status | Pages | Deadline extraction | Deadlines saved |",
            "|---|---|---|---|---|",
        ]
        lines += [
            f"| {d.course} | {d.status} | {d.pages}/{d.expected_pages} | {d.extraction} "
            f"| {d.deadlines} |"
            for d in self.docs
        ]
        lines += [
            "",
            "| Check | Result |",
            "|---|---|",
            f"| Questions answered (HTTP 200) | {sum(not a.error for a in self.answers)}"
            f"/{len(self.answers)} |",
            f"| Citation accuracy | {citation_accuracy(self.answers)} |",
            f"| Not-found accuracy | {not_found_accuracy(self.answers)} |",
            f"| Rate limit | 429 after {self.rate_limited_after} more asks, "
            f"Retry-After {self.retry_after} s |"
            if self.rate_limited_after is not None
            else "| Rate limit | never enforced |",
        ]
        if not self.real_models:
            lines.append("\n(Offline stand-ins: answer scores are informational.)")
        return "\n".join(lines) + "\n"


# --- talking to the cluster ---


class Student:
    def __init__(self, client: httpx.Client, email: str) -> None:
        self.client, self.email = client, email

    def sign_in(self, read_outbox: Callable[[], str], poll: float) -> None:
        r = self.client.post("/auth/request-code", json={"email": self.email})
        r.raise_for_status()
        code = None
        for _ in range(30):  # the code is written before the 202 returns; retries cover lag
            if code := latest_code(read_outbox(), mask(self.email)):
                break
            time.sleep(poll)
        if code is None:
            raise RuntimeError(f"no sign-in code arrived for {mask(self.email)}")
        r = self.client.post("/auth/verify", json={"email": self.email, "code": code})
        r.raise_for_status()
        self.client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

    def upload(self, course: str, pdf: bytes, s3_url: str) -> str:
        r = self.client.post(
            "/documents",
            json={
                "course_name": course,
                "filename": f"{course}.pdf",
                "size_bytes": len(pdf),
                "content_type": "application/pdf",
            },
        )
        r.raise_for_status()
        created = r.json()
        upload = created["upload"]
        # Straight to S3, as the browser does; the API never sees the file.
        s3 = self.client.post(
            rewrite_upload_url(upload["url"], s3_url),
            data=upload["fields"],
            files={"file": (f"{course}.pdf", pdf, "application/pdf")},
            headers={"Authorization": ""},  # S3 must not get our API token
        )
        s3.raise_for_status()
        return str(created["document"]["id"])

    def document(self, doc_id: str) -> dict[str, Any]:
        r = self.client.get(f"/documents/{doc_id}")
        r.raise_for_status()
        return dict(r.json())

    def deadline_count(self, doc_id: str) -> int:
        r = self.client.get("/deadlines", params={"document_id": doc_id, "limit": 100})
        r.raise_for_status()
        return len(r.json()["items"])

    def ask(self, q: Question) -> AnswerResult:
        r = self.client.post("/ask", json={"question": q.text})
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        return answer_result(q, r.status_code, body)


def wait_until_processed(
    student: Student, doc_ids: list[str], timeout: float, poll: float
) -> dict[str, dict[str, Any]]:
    """Poll until every document is indexed and its deadline run has finished.

    O(documents) requests per round; finished documents are not asked about again.
    """
    latest: dict[str, dict[str, Any]] = {}
    pending = set(doc_ids)
    deadline = time.monotonic() + timeout
    while True:
        for doc_id in sorted(pending):
            doc = latest[doc_id] = student.document(doc_id)
            failed = doc["status"] == "failed"
            finished = doc["status"] == "ready" and doc["extraction_status"] in ("done", "failed")
            if failed or finished:
                pending.discard(doc_id)
        if not pending or time.monotonic() >= deadline:
            return latest
        time.sleep(poll)


def run(
    *,
    api_url: str,
    s3_url: str,
    read_outbox: Callable[[], str],
    transport: httpx.BaseTransport | None = None,
    real_models: bool = False,
    poll_seconds: float = 2.0,
    ready_timeout_seconds: float = 300.0,
) -> ClusterReport:
    started = time.perf_counter()
    report = ClusterReport(real_models=real_models)
    shares = split_questions(QUESTIONS, len(STUDENTS))
    students = []
    for email in STUDENTS:
        client = httpx.Client(base_url=api_url, timeout=60, transport=transport)
        student = Student(client, email)
        student.sign_in(read_outbox, poll_seconds)
        students.append(student)

    # Every student uploads every syllabus, so each one's questions can be answered.
    for student in students:
        ids = [student.upload(s.course, make_pdf(s.pages), s3_url) for s in SYLLABI]
        docs = wait_until_processed(student, ids, ready_timeout_seconds, poll_seconds)
        if student is students[0]:  # one student's documents describe the pipeline
            for s, doc_id in zip(SYLLABI, ids, strict=True):
                d = docs[doc_id]
                report.docs.append(
                    DocResult(
                        s.course,
                        d["status"],
                        d.get("page_count"),
                        len(s.pages),
                        d.get("extraction_status", "?"),
                        student.deadline_count(doc_id) if d["status"] == "ready" else 0,
                    )
                )

    for student, questions in zip(students, shares, strict=True):
        report.answers += [student.ask(q) for q in questions]

    # Redis-backed limit: keep asking until 429. Each ask takes a token whether or not it
    # is served from the answer cache, so at most HOURLY_ASK_LIMIT more are ever needed.
    first = students[0]
    for extra in range(HOURLY_ASK_LIMIT + 5):
        r = first.client.post("/ask", json={"question": LIMIT_PROBE})
        if r.status_code == 429:
            report.rate_limited_after, report.retry_after = extra, r.headers.get("Retry-After")
            break

    for student in students:
        student.client.close()
    report.seconds = time.perf_counter() - started
    return report


def kubectl_outbox(namespace: str, selector: str, path: str) -> Callable[[], str]:
    """Reads the file email outbox from every API pod (the code is on whichever pod
    served /auth/request-code). Dev/test only: the chart refuses this backend in prod."""

    def read() -> str:
        pods = subprocess.run(  # noqa: S603  (fixed argv, no shell)
            ["kubectl", "get", "pods", "-n", namespace, "-l", selector, "-o", "name"],  # noqa: S607
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split()
        out = []
        for pod in pods:
            result = subprocess.run(  # noqa: S603
                ["kubectl", "exec", "-n", namespace, pod, "--", "cat", path],  # noqa: S607
                capture_output=True,
                text=True,
            )
            out.append(result.stdout)  # a pod that sent no codes yet has no file: fine
        return "\n".join(out)

    return read


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--api", default="http://localhost:8080", help="the API's URL")
    parser.add_argument("--s3", default="http://localhost:4566", help="S3 (LocalStack) URL")
    parser.add_argument("--namespace", default="default")
    parser.add_argument(
        "--selector",
        default="app.kubernetes.io/instance=syllabi,app.kubernetes.io/component=api",
        help="label selector for the API pods (they hold the sign-in outbox)",
    )
    parser.add_argument("--outbox", default="/tmp/syllabi-outbox.jsonl")  # noqa: S108
    parser.add_argument(
        "--real", action="store_true", help="the cluster uses real models: apply thresholds"
    )
    args = parser.parse_args()

    report = run(
        api_url=args.api,
        s3_url=args.s3,
        read_outbox=kubectl_outbox(args.namespace, args.selector, args.outbox),
        real_models=args.real,
    )
    text = report.markdown()
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):  # shown on the CI run's page
        with open(summary, "a") as f:
            f.write(text)
    if problems := report.problems():
        for problem in problems:
            print(f"CLUSTER EVAL FAILED: {problem}", file=sys.stderr)
            if os.environ.get("GITHUB_ACTIONS") == "true":
                print(f"::error title=k8s-integration::{problem}")
        raise SystemExit(1)
    print("Cluster eval passed.")


if __name__ == "__main__":
    main()

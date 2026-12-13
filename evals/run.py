"""`make eval`: measure answer and extraction quality on the fictional evaluation set.

Runs the production code end to end, with no shortcuts:
  1. Each syllabus becomes a PDF in S3 (LocalStack) and goes through ingest_document():
     PDF parsing, chunking, Voyage embeddings, pgvector.
  2. run_extraction() runs the Claude deadline agent on it, exactly as after an upload.
  3. Each of the 40 questions goes through answer_question(), the same code as /ask:
     embed, HNSW top 5, Claude, citation validation.
Then it prints a report and exits non-zero if quality falls below the thresholds.

Uses its own database (syllabi_eval) and bucket, so dev and test data are never touched.
`--fake` swaps Claude and Voyage for the offline stand-ins: free, used by `make test` to
check the harness itself (scores are meaningless then, so no thresholds apply).

Cost: one real run is roughly $2-3 of Claude usage (40 answers, 5 extractions).
"""

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from datetime import time as dtime
from pathlib import Path
from typing import Any

EVALS_DIR = Path(__file__).resolve().parent
REPO = EVALS_DIR.parent
API_DIR = REPO / "api"
RESULTS_DIR = EVALS_DIR / "results"
README = REPO / "README.md"
README_START, README_END = "<!-- eval:start -->", "<!-- eval:end -->"

CITATION_THRESHOLD = 0.85
RECALL_THRESHOLD = 0.90


def configure_env(fake: bool) -> None:
    """Point the app at the eval database and bucket. Must run before any `app` import,
    because settings are read once. Real environment variables win over .env."""
    os.environ.update(
        {
            "APP_ENV": "test",
            "DATABASE_URL": os.environ.get(
                "EVAL_DATABASE_URL",
                "postgresql+psycopg://syllabi:syllabi@localhost:5432/syllabi_eval",
            ),
            "S3_BUCKET": "syllabi-uploads-eval",
            "EMBEDDING_BACKEND": "fake" if fake else "voyage",
            "AI_BACKEND": "fake" if fake else "claude",
        }
    )
    # Needed by settings but unused here (nothing is signed); CI has no .env file.
    os.environ.setdefault("JWT_SECRET", "eval-only-not-a-secret-0123456789abcdef")
    os.environ.setdefault("AWS_ENDPOINT_URL", "http://localhost:4566")  # LocalStack
    os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
    os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")
    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    sys.path.insert(0, str(API_DIR))


configure_env(fake="--fake" in sys.argv)

# ruff: noqa: E402  (the app must be imported after configure_env)
import uuid

import anthropic
from alembic import command
from alembic.config import Config
from app.ai_fakes import FakeAnswerer, FakeExtractor
from app.anthropic_client import get_anthropic_client
from app.ask.answerer import Answerer, AnswerUnavailable
from app.ask.pipeline import answer_question
from app.aws import s3_client
from app.config import get_settings
from app.db import get_engine, get_sessionmaker, user_session
from app.deps import build_claude_answerer
from app.embeddings import Embedder, EmbeddingError, get_embedder
from app.extraction.agent import ExtractionModel, build_claude_extraction_model
from app.extraction.service import run_extraction
from app.extraction.validation import Term
from app.ingestion.events import upload_key
from app.ingestion.pipeline import ingest_document
from app.models import Deadline, Document, User
from fpdf import FPDF
from sqlalchemy import create_engine, insert, make_url, select, text

from dataset import QUESTIONS, SYLLABI, Question, Syllabus
from metrics import (
    AnswerResult,
    CitedPage,
    Extracted,
    ExtractionScore,
    Ratio,
    citation_accuracy,
    not_found_accuracy,
    score_extraction,
    total,
)

# --- setup ---


def make_pdf(pages: tuple[str, ...]) -> bytes:
    """One PDF page per string; fails loudly if any text would spill onto an extra page,
    since expected page numbers depend on it."""
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_font("Helvetica", size=10)
    for page_text in pages:
        pdf.add_page()
        before = pdf.page_no()
        pdf.multi_cell(0, 5, page_text)
        if pdf.page_no() != before:
            raise ValueError("a syllabus page doesn't fit on one PDF page")
    return bytes(pdf.output())


def fresh_database() -> None:
    """Create syllabi_eval if needed, migrate it, and empty it. One TRUNCATE: O(1)."""
    url = make_url(get_settings().sqlalchemy_url)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}
        )
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))  # our own constant name
    admin.dispose()
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "migrations"))
    command.upgrade(cfg, "head")
    with get_engine().begin() as conn:
        conn.execute(text("TRUNCATE users, login_codes CASCADE"))


def ensure_bucket() -> None:
    s3 = s3_client()
    bucket = get_settings().s3_bucket
    if bucket not in {b["Name"] for b in s3.list_buckets().get("Buckets", [])}:
        s3.create_bucket(Bucket=bucket)


def upload_and_ingest(user_id: uuid.UUID, syllabus: Syllabus, embedder: Embedder) -> uuid.UUID:
    """The upload flow: PDF to S3, a 'processing' row, then the ingestion worker's code."""
    doc_id = uuid.uuid4()
    key = upload_key(user_id, doc_id)
    s3 = s3_client()
    bucket = get_settings().s3_bucket
    s3.put_object(Bucket=bucket, Key=key, Body=make_pdf(syllabus.pages))
    with get_sessionmaker()() as db:
        db.execute(
            insert(Document).values(
                id=doc_id,
                user_id=user_id,
                course_name=syllabus.course,
                filename=f"{syllabus.course}.pdf",
                s3_key=key,
            )
        )
        db.commit()
    ingest_document(user_id, doc_id, s3=s3, bucket=bucket, embedder=embedder)
    with get_sessionmaker()() as db:
        doc = db.get_one(Document, doc_id)
        if doc.status != "ready" or doc.page_count != len(syllabus.pages):
            raise RuntimeError(f"{syllabus.course} failed ingestion: {doc.failure_reason}")
    return doc_id


# --- running the evaluation ---


def extract(
    user_id: uuid.UUID, doc_id: uuid.UUID, syllabus: Syllabus, model: ExtractionModel
) -> ExtractionScore:
    # As in production, the valid date window comes from the upload date; here the student
    # uploads two weeks before the term starts.
    uploaded = datetime.combine(syllabus.term[0] - timedelta(days=14), dtime(12), UTC)
    run_extraction(user_id, doc_id, model=model, automatic=True, term=Term.around(uploaded))
    with get_sessionmaker()() as db:
        rows = db.scalars(
            select(Deadline).where(Deadline.document_id == doc_id).order_by(Deadline.due_date)
        ).all()
    extracted = [
        Extracted(
            d.title, d.due_date, None if d.weight_percent is None else float(d.weight_percent)
        )
        for d in rows
    ]
    return score_extraction(syllabus.course, syllabus.deadlines, extracted)


def ask(user_id: uuid.UUID, q: Question, embedder: Embedder, answerer: Answerer) -> AnswerResult:
    try:
        with user_session(user_id) as db:
            out = answer_question(db, user_id, q.text, None, embedder=embedder, answerer=answerer)
    except (EmbeddingError, AnswerUnavailable) as exc:
        return AnswerResult(q, False, (), error=type(exc).__name__)
    cited = tuple(CitedPage(c.course_name, c.page) for c in out.answer.citations)
    return AnswerResult(q, out.answer.found, cited)


@dataclass(frozen=True, slots=True)
class Report:
    answers: list[AnswerResult]
    extraction: list[ExtractionScore]
    backend: str
    seconds: float

    @property
    def citation(self) -> Ratio:
        return citation_accuracy(self.answers)

    @property
    def not_found(self) -> Ratio:
        return not_found_accuracy(self.answers)

    def failures(self) -> list[str]:
        recall = total(self.extraction)[0]
        problems = []
        if self.citation.value < CITATION_THRESHOLD:
            problems.append(f"citation accuracy {self.citation} is below {CITATION_THRESHOLD:.0%}")
        if recall.value < RECALL_THRESHOLD:
            problems.append(f"extraction recall {recall} is below {RECALL_THRESHOLD:.0%}")
        return problems


def check_keys(embedder: Embedder) -> None:
    """Fail in seconds, naming the bad key, instead of deep inside ingestion. One tiny
    Voyage call and one free token count; nothing is printed except the HTTP status."""
    try:
        embedder.embed_query("key check")
    except EmbeddingError as exc:
        raise SystemExit(f"Voyage check failed: {exc}. Check VOYAGE_API_KEY.") from exc
    try:
        get_anthropic_client().messages.count_tokens(
            model=get_settings().anthropic_model,
            messages=[{"role": "user", "content": "key check"}],
        )
    except anthropic.APIStatusError as exc:
        raise SystemExit(
            f"Claude check failed (HTTP {exc.status_code}). Check ANTHROPIC_API_KEY."
        ) from exc


def run(fake: bool, jobs: int) -> Report:
    started = time.perf_counter()
    if not fake:
        s = get_settings()
        missing = [
            n
            for n, v in (
                ("ANTHROPIC_API_KEY", s.anthropic_api_key),
                ("VOYAGE_API_KEY", s.voyage_api_key),
            )
            if v is None
        ]
        if missing:
            raise SystemExit(
                f"{' and '.join(missing)} must be set for a real eval (or use --fake)."
            )
    fresh_database()
    ensure_bucket()
    embedder = get_embedder()
    if not fake:
        check_keys(embedder)
    answerer: Answerer = FakeAnswerer() if fake else build_claude_answerer()
    extractor: ExtractionModel = FakeExtractor() if fake else build_claude_extraction_model()

    with get_sessionmaker()() as db:
        user_id = db.scalars(insert(User).values(email="eval@example.edu").returning(User.id)).one()
        db.commit()
    print(f"Ingesting {len(SYLLABI)} syllabi…", file=sys.stderr)
    doc_ids = [upload_and_ingest(user_id, s, embedder) for s in SYLLABI]

    # Model calls are network-bound, so a few threads cut the wall-clock time; each thread
    # opens its own DB session. Work is O(syllabi + questions) model calls.
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        print("Extracting deadlines…", file=sys.stderr)
        scores = list(
            pool.map(
                lambda pair: extract(user_id, pair[0], pair[1], extractor),
                zip(doc_ids, SYLLABI, strict=True),
            )
        )
        print(f"Asking {len(QUESTIONS)} questions…", file=sys.stderr)
        answers = list(pool.map(lambda q: ask(user_id, q, embedder, answerer), QUESTIONS))

    backend = (
        "offline fakes"
        if fake
        else f"{get_settings().anthropic_model} + {get_settings().voyage_model}"
    )
    return Report(answers, scores, backend, time.perf_counter() - started)


# --- reporting ---


def summary_table(r: Report) -> str:
    recall, precision, weights = total(r.extraction)
    rows = [
        (
            "Citation accuracy (cited page matches expected)",
            r.citation,
            f"≥ {CITATION_THRESHOLD:.0%}",
        ),
        ("Not-found accuracy (unanswerable questions)", r.not_found, "—"),
        ("Extraction recall", recall, f"≥ {RECALL_THRESHOLD:.0%}"),
        ("Extraction precision", precision, "—"),
        ("Deadline weight accuracy", weights, "—"),
    ]
    lines = ["| Metric | Result | Threshold |", "|---|---|---|"]
    lines += [f"| {name} | {ratio} | {bar} |" for name, ratio, bar in rows]
    return "\n".join(lines)


def full_report(r: Report) -> str:
    out = [
        f"# Syllabi evaluation — {datetime.now(UTC):%Y-%m-%d}",
        f"Model: {r.backend}. {len(SYLLABI)} fictional syllabi, {len(QUESTIONS)} questions. "
        f"Took {r.seconds:.0f} s.",
        "",
        summary_table(r),
        "",
        "## Extraction by course",
        "| Course | Recall | Precision | Weights |",
        "|---|---|---|---|",
    ]
    out += [
        f"| {s.course} | {s.recall} | {s.precision} | {Ratio(s.weights_right, s.weights_known)} |"
        for s in r.extraction
    ]
    misses = [
        f"- {s.course}: missed {'/'.join(m.keywords)} on {m.due}"
        for s in r.extraction
        for m in s.missed
    ] + [f'- {s.course}: extra "{e.title}" on {e.due}' for s in r.extraction for e in s.extra]
    wrong = [a for a in r.answers if not a.correct]
    out += ["", "## Extraction mistakes", *(misses or ["None."]), "", "## Wrong answers"]
    for a in wrong:
        expected = (
            f"{a.question.course} p.{','.join(map(str, a.question.pages))}"
            if a.question.answerable
            else "not found"
        )
        got = a.error or (
            ", ".join(f"{c.course} p.{c.page}" for c in a.citations) if a.found else "not found"
        )
        out.append(f"- {a.question.text} — expected {expected}, got {got or 'no citation'}")
    if not wrong:
        out.append("None.")
    return "\n".join(out) + "\n"


def write_outputs(r: Report, write_readme: bool) -> None:
    RESULTS_DIR.mkdir(exist_ok=True)
    report = full_report(r)
    (RESULTS_DIR / "latest.md").write_text(report)
    details: dict[str, Any] = {
        "backend": r.backend,
        "answers": [
            {
                "question": a.question.text,
                "correct": a.correct,
                "found": a.found,
                "error": a.error,
                "citations": [asdict(c) for c in a.citations],
            }
            for a in r.answers
        ],
        "extraction": [
            {
                "course": s.course,
                "matched": s.matched,
                "expected": s.expected,
                "extracted": s.extracted,
                "missed": [{"keywords": m.keywords, "due": m.due.isoformat()} for m in s.missed],
                "extra": [{"title": e.title, "due": e.due.isoformat()} for e in s.extra],
            }
            for s in r.extraction
        ],
    }
    (RESULTS_DIR / "latest.json").write_text(json.dumps(details, indent=2))
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):  # shown on the CI run's page
        with open(summary, "a") as f:
            f.write(report)
    if write_readme:
        table = (
            f"{README_START}\n_Last run {datetime.now(UTC):%Y-%m-%d} with {r.backend}: "
            f"{len(SYLLABI)} fictional syllabi, {len(QUESTIONS)} questions "
            f"({sum(not q.answerable for q in QUESTIONS)} unanswerable), "
            f"{sum(len(s.deadlines) for s in SYLLABI)} labelled deadlines._\n\n"
            f"{summary_table(r)}\n{README_END}"
        )
        readme = README.read_text()
        start, end = readme.index(README_START), readme.index(README_END) + len(README_END)
        README.write_text(readme[:start] + table + readme[end:])


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--fake", action="store_true", help="offline stand-ins: free, no thresholds"
    )
    parser.add_argument("--jobs", type=int, default=4, help="parallel model calls (default 4)")
    parser.add_argument(
        "--write-readme", action="store_true", help="update the README results table"
    )
    args = parser.parse_args()

    report = run(args.fake, args.jobs)
    write_outputs(report, args.write_readme and not args.fake)
    print(full_report(report))
    if args.fake:
        print("(--fake: offline stand-ins, so thresholds are not applied)")
        return
    if problems := report.failures():
        print("EVAL FAILED: " + "; ".join(problems), file=sys.stderr)
        raise SystemExit(1)
    print("Eval passed.")


def report_to_ci(message: str) -> None:
    """On GitHub Actions, also post the failure as an annotation: annotations show on the
    run's summary page and through the public API, unlike the full log."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::error title=eval::{message}")


if __name__ == "__main__":
    try:
        main()
    except SystemExit as exc:
        if isinstance(exc.code, str):  # our own messages: they name keys, never values
            report_to_ci(exc.code)
        elif exc.code:
            report_to_ci("quality fell below a threshold (see the report in the log)")
        raise
    except Exception as exc:
        # Type and message only. Our errors carry ids and HTTP statuses, never keys or text.
        report_to_ci(f"{type(exc).__name__}: {exc}")
        raise

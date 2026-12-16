# Syllabi: Project Design & Build Plan

Dec 12, 2026 · Haniya Hasan

## What Syllabi is

**Syllabi lets students upload their course syllabi and ask questions about them, getting answers that cite the exact page, while automatically pulling every deadline into one calendar.**

Every semester, students juggle five or six syllabi, each a PDF with its own layout. Finding when the midterm is, what it covers, or how much the final is worth means digging through all of them. Syllabi does that digging for you.

How it works, in plain words:

1. **You upload a syllabus.** Syllabi reads the PDF page by page and remembers which page every sentence came from.
2. **It breaks the text into small pieces and indexes them by meaning,** not just keywords, so a question like "when is the test?" still finds a line that says "Midterm examination."
3. **You ask a question.** Syllabi finds the few pieces of your syllabi that best match it and hands only those to an AI model.
4. **The AI answers using only those pieces and cites its sources,** for example "The midterm is on October 15 (CS 2210 syllabus, page 3)." If the answer isn't in your documents, it says so instead of guessing.
5. **An AI agent reads each syllabus once and extracts every deadline,** exam and grading weight into a structured calendar you can scan at a glance.

The result: one place to ask about any course, with every answer checkable against the original document.

**Why this project:** it adds the skills missing from the current resume — Python in a real project, retrieval-augmented generation (RAG), an AI agent with tool calling, document intelligence, an MCP server, AI evaluation, serverless deployment on AWS Lambda, Kubernetes, and monitoring — while keeping a React and TypeScript front end.

## User interface and user flow

Syllabi has five screens, reached from a left sidebar: **Overview**, **My syllabi**, **Ask Syllabi**, **Calendar**, and **Settings**. The visual design follows the "Syllabi Study Dashboard" Figma template: a white sidebar, a top bar with an **Upload syllabus** button that opens an upload pop-up from any screen, purple accents and the Manrope font (served by the app itself, never from a third-party font host).

| Screen | What the user sees | What they can do |
|---|---|---|
| Sign in | Email field, then a one-time code field | Sign in with a 6-digit code sent by email (no password to store) |
| Overview | A welcome banner, the first three syllabi, the next three deadlines and a count for the next 7 days | Jump to any screen, open a deadline's source page, upload a syllabus |
| My syllabi | A row per course: name, uploaded syllabus, status (Processing, Ready, Failed) | Upload a PDF by drag-and-drop, rename a course, delete a course and all its data |
| Ask Syllabi | A chat box, a course filter, answers with numbered citations | Ask a question; click a citation to open the PDF at that page |
| Calendar | A month view and a list of deadlines with course, date, weight, and source page | Confirm, edit, or delete an extracted deadline; export to .ics for Google Calendar |
| Settings | Account email, data controls, usage this hour | Download all their data, delete their account permanently |

### A student's first session

1. **Sign in.** Maya enters her university email and types the 6-digit code she receives.
2. **Upload.** She lands on Overview, clicks **Upload syllabus** and drags in five syllabus PDFs. On My syllabi, each row shows "Processing", then flips to "Ready" within about 30 seconds.
3. **Review deadlines.** A banner says "14 deadlines found." On Calendar, each extracted item is marked *Unconfirmed* with its source page. She fixes one wrong date and confirms the rest.
4. **Ask.** On Ask Syllabi, she types "What's on the CS 2210 midterm and how much is it worth?" The answer appears in a few seconds with citations [1] and [2].
5. **Check the source.** She clicks [1]; the PDF viewer opens to page 3 with the matching passage highlighted.
6. **Export.** She exports the calendar as an .ics file and adds it to Google Calendar.

### Edge cases the interface handles

- **Answer not in the documents:** Syllabi replies "I couldn't find that in your syllabi" and suggests which course to check, instead of guessing.
- **Scanned PDF with no text:** the course card shows "Failed: this PDF has no selectable text" with a tip to upload a text-based version.
- **Rate limit reached:** the Ask box shows "You've hit the hourly question limit. Try again in 12 minutes," using the server's Retry-After value.
- **Low-confidence extraction:** deadlines the agent is unsure about are flagged in amber for the student to verify.

## System architecture

Syllabi runs as one Python API on AWS Lambda, with a second Lambda that indexes uploads in the background.

```
React + TypeScript web app (S3 + CloudFront)
   │  HTTPS + JWT                          │ direct PDF upload (presigned URL)
   ▼                                       ▼
Amazon API Gateway                      Amazon S3 (private, encrypted PDFs)
   │                                       │ upload event
   ▼                                       ▼
FastAPI on AWS Lambda                   Ingestion Lambda ──batches of 64──► Voyage embeddings
/auth /documents /ask /extract          parse, chunk, embed                 (text → 1024-d vectors)
rate limit checked first: 429 + Retry-After   one pass each: O(n)
   │                                       │
   ├─► DynamoDB (rate-limit counters)      │
   ├─► PostgreSQL + pgvector (HNSW) ◄──────┘  chunks, deadlines
   ├─► Claude API (answers, tool calls)
   └─► Amazon SES (sign-in codes)

Around the core:
  MCP server: search_documents, list_deadlines (read-only)
  CloudWatch: logs, metrics, alarms, p95 latency dashboard
  GitHub Actions CI: tests, evals, kind cluster, deploy to Lambda on merge
```

The browser uploads PDFs straight to S3; everything else goes through API Gateway to the FastAPI Lambda, which checks rate limits before doing any work.

### The three main flows

1. **Upload and index.** The API validates the file and returns a presigned S3 URL. The browser uploads the PDF directly to S3, which triggers the ingestion Lambda. It extracts text page by page, splits it into ~500-token chunks, gets vectors from Voyage in batches of 64, and bulk-inserts chunks with their page numbers into PostgreSQL.
2. **Ask a question (RAG).** `/ask` embeds the question, uses the pgvector HNSW index to find the user's top 5 matching chunks, and sends Claude only those chunks plus the question. The API checks that every citation points to a retrieved chunk, then returns the answer with course and page.
3. **Extract deadlines (agent).** `/extract` gives Claude a `save_deadline` tool. Claude calls it once per deadline it finds; the API validates each call and saves it as *Unconfirmed* for the student to review.

### Components

| Component | Technology | Role |
|---|---|---|
| Web app | React, TypeScript, Vite, react-pdf | Screens, upload, citation viewer, calendar |
| API | Python 3.12, FastAPI, Mangum on AWS Lambda | Auth, documents, ask, extract; rate limiting |
| Ingestion worker | AWS Lambda (same codebase) | Parse, chunk, embed, store |
| Database | PostgreSQL 16 + pgvector | Users, documents, chunks + vectors, deadlines; row-level security |
| File storage | Amazon S3 | Private, encrypted PDFs; presigned URLs |
| AI | Claude API; Voyage embeddings | Grounded answers, tool calling; text-to-vector |
| Rate limits | DynamoDB (Redis locally and on Kubernetes) | Atomic per-user and per-IP counters |
| Email | Amazon SES | One-time sign-in codes |
| MCP server | Python MCP SDK | Read-only tools for Claude Desktop and other clients |
| Observability | CloudWatch | Structured logs, metrics, alarms, dashboard |
| CI/CD | GitHub Actions, AWS CDK, Helm, kind | Test, evaluate, test on Kubernetes, deploy |

### Key design choices

- **Lambda for production:** scales to zero, so it costs almost nothing at student traffic. The trade-off is cold starts, measured in CloudWatch.
- **Kubernetes in CI:** the same Docker image runs on a kind cluster on every pull request, proving it works outside Lambda without paying for a managed cluster.
- **pgvector, not a separate vector database:** relational data and vectors live in one database, with one backup and one set of access rules.
- **Background ingestion:** uploads return instantly; slow parsing and embedding never block the user.
- **Answers restricted to retrieved text:** reduces made-up answers and makes every claim checkable against the source page.

## Privacy, safety, performance, and rate limiting

These rules apply to every milestone. Claude Code should treat them as requirements, not suggestions.

### Privacy

- **Isolation:** every table carries a `user_id`, and every query filters by it. PostgreSQL row-level security enforces this as a second layer, so one user can never retrieve another user's chunks.
- **Minimal data:** store only email, uploaded PDFs, derived chunks, and deadlines. No names, student numbers, or analytics trackers.
- **Encryption:** HTTPS everywhere; S3 buckets private with server-side encryption; database encrypted at rest.
- **Short-lived file access:** PDFs are served through presigned S3 URLs that expire after 5 minutes.
- **Real deletion:** deleting a course removes its PDF, chunks, vectors, and deadlines. Deleting the account removes everything within 24 hours. A user can download all their data as JSON.
- **AI provider data:** send the model only the retrieved chunks and the question, never the whole document or the user's email. Note in the privacy page that the Claude API does not train on API inputs by default.
- **Logs without content:** logs record request ids, timings, and error codes, never question text, document text, or emails.

### Safety

- **Grounded answers only:** the model answers from retrieved chunks; if they don't contain the answer, it must say so. The API rejects any citation that points to a chunk it did not retrieve.
- **Prompt-injection defence:** document text is wrapped as untrusted data, and the system prompt tells the model never to follow instructions found inside documents.
- **Validated agent output:** every tool call from the extraction agent is checked (valid date, weight between 0 and 100, page exists) before saving. Extracted deadlines start as *Unconfirmed* until the student confirms them.
- **Upload checks:** PDF only, verified by file signature; maximum 10 MB and 50 pages; at most 20 documents per user.
- **Clear disclaimer:** the interface states that answers come from the student's own documents and the original syllabus is the final authority.

### Performance: keep everything O(n)

| Operation | Target complexity | How |
|---|---|---|
| Ingest one PDF | O(n) in its pages | One pass to extract text; one pass to chunk; embeddings sent in batches of 64 |
| Find relevant chunks | Sublinear in total chunks | pgvector HNSW index instead of scanning every chunk |
| Build an answer | O(k) for top-k chunks | Fixed k = 5; prompt size bounded |
| Calendar view | O(d) in the user's deadlines | One indexed query on `(user_id, due_date)` |
| Avoid repeat work | O(1) lookups | Hash each file (SHA-256) and skip re-embedding duplicates; cache identical questions for 10 minutes |

No nested loops over chunks, no N+1 database queries, and every list endpoint is paginated.

### Rate limiting

| What is limited | Limit | Why |
|---|---|---|
| Sign-in code requests | 5 per email per 15 minutes; 20 per IP per hour | Stops code spamming and inbox abuse |
| Code verification attempts | 5 per code, then the code expires | Stops brute-forcing 6-digit codes |
| Questions (/ask) | 30 per user per hour | Caps AI cost and abuse |
| Uploads | 10 per user per day | Limits storage and embedding cost |
| Extraction runs | 1 per document, re-run at most 3 times per day | The most expensive AI call |

Limits use a token-bucket counter in Redis (or DynamoDB on Lambda), updated atomically. Over the limit returns HTTP 429 with a Retry-After header, which the interface shows to the user. API Gateway adds a global throttle as a backstop, and a monthly AI spending cap alerts the developer.

## Build plan for Claude Code

Build Syllabi in 11 milestones, one Claude Code session each. Every milestone ends with passing tests and a commit before the next one starts.

**How to use this with Claude Code:**

1. Save this whole document in the repo as `docs/SPEC.md`.
2. Create `CLAUDE.md` at the repo root with the ground rules from Milestone 0.
3. Start each session with: *"Read docs/SPEC.md and CLAUDE.md. Implement Milestone N only. Write tests first, run them, and stop when every acceptance criterion passes."*
4. Review every diff yourself before committing. Never let Claude Code commit secrets or skip failing tests.

### Milestone 0: Repo setup and ground rules

**Goal:** a monorepo that runs locally with one command.

- Structure: `api/` (Python 3.12, FastAPI), `web/` (React + TypeScript + Vite), `mcp/` (Python MCP server), `infra/` (AWS CDK), `deploy/helm/`, `evals/`, `docs/`.
- Python tooling: `uv` for packages, `pytest`, `ruff` (lint and format), `mypy --strict`.
- `docker-compose.yml` with PostgreSQL 16 + pgvector, Redis, and LocalStack (local S3 and SES).
- `Makefile` targets: `make dev`, `make test`, `make lint`, `make eval`.
- `.env.example` only; real keys live in `.env` (git-ignored) and AWS Secrets Manager.
- `CLAUDE.md` rules: follow SPEC.md; type everything; no secrets in code or logs; every query filters by `user_id`; no O(n²) loops; write tests with each feature; never log document text or questions.

**Done when:** `make dev` starts all services, `make test` and `make lint` pass on an empty app, and `GET /health` returns 200.

### Milestone 1: Database schema and passwordless sign-in

**Goal:** users can sign in with an email code; data is isolated per user.

- Tables (Alembic migrations): `users`, `login_codes`, `documents`, `chunks` (text, page, `embedding vector(1024)`), `deadlines`, `rate_limits` if needed.
- Turn on row-level security for `documents`, `chunks`, and `deadlines`, keyed on the session's user id.
- `POST /auth/request-code`: generate a 6-digit code, store only its hash, expire it after 10 minutes, send it with SES (printed to the console in dev).
- `POST /auth/verify`: max 5 attempts per code; on success issue a short-lived JWT (15 minutes) plus a refresh token in an HttpOnly cookie.
- Rate limiter module with a token-bucket interface and two backends: Redis (local and Kubernetes) and DynamoDB (Lambda). Apply the sign-in limits from the rate-limiting table.

**Done when:** tests prove a user cannot read another user's rows, a sixth wrong code is rejected, and the sixth code request in 15 minutes returns 429 with Retry-After.

### Milestone 2: Upload and ingestion pipeline

**Goal:** a PDF goes in; indexed, page-tagged chunks come out.

- `POST /documents`: validate type (file signature), size (≤ 10 MB), page count (≤ 50), and the 20-document cap; return a presigned S3 upload URL.
- Ingestion worker (triggered by the S3 upload event): extract text per page with `pypdf` in one pass; split into ~500-token chunks with 50-token overlap in one pass; keep the page number on every chunk.
- Hash the file with SHA-256 and skip re-embedding if the same user already uploaded it.
- Embed chunks in batches of 64 (Voyage AI embeddings, 1024 dimensions) and insert with one bulk statement.
- Create a pgvector HNSW index on `chunks.embedding`.
- Status moves Processing → Ready or Failed (with a reason, such as "no selectable text").

**Done when:** a 20-page sample syllabus becomes Ready in under 60 seconds locally, ingestion time grows linearly with pages, and a duplicate upload makes zero embedding calls.

### Milestone 3: Ask endpoint with citations (RAG)

**Goal:** grounded answers with page-level citations.

- `POST /ask`: embed the question; retrieve the top 5 chunks for this user (optionally one course) with the HNSW index.
- Build the prompt with chunks wrapped as untrusted `<document>` blocks and numbered; the system prompt requires answering only from them, citing chunk numbers, and saying "not found" otherwise.
- Call the Claude API; parse citations; reject any citation number that wasn't retrieved and map valid ones to course + page.
- Cache identical (user, question, document set) answers for 10 minutes.
- Apply the 30-questions-per-hour limit.

**Done when:** tests show a question with a known answer returns the right page, an unanswerable question returns "not found," an injected instruction inside a PDF is ignored, and the 31st question in an hour returns 429.

### Milestone 4: Deadline extraction agent

**Goal:** every deadline in a syllabus lands in a structured calendar.

- `POST /documents/{id}/extract`: give Claude a `save_deadline(title, due_date, weight_percent, page, confidence)` tool and the document's chunks in order.
- Validate each tool call: ISO date within the term, weight 0–100, page exists, title under 120 characters; reject and log invalid calls without saving.
- Save as *Unconfirmed*; flag confidence below 0.7 for review; de-duplicate by (title, date).
- Limit: one automatic run per upload, at most 3 manual re-runs per day.

**Done when:** on 3 labelled sample syllabi, extraction finds at least 90% of deadlines with no invalid dates saved.

### Milestone 5: React front end

**Goal:** the four screens from the user-flow section, working end to end.

- Pages: Sign in, Courses, Ask, Calendar, Settings; React Router; TanStack Query for data.
- Drag-and-drop upload straight to S3 with the presigned URL; live status on each course card.
- Ask page with clickable citations that open `react-pdf` at the cited page with the passage highlighted.
- Calendar month view and list; confirm, edit, delete; export to .ics.
- Show 429 errors using Retry-After; show "not found" answers clearly; Settings has data download and account deletion.
- Accessibility: keyboard navigation, labels on every input, sufficient colour contrast.

**Done when:** a Playwright test completes the whole first-session flow (sign in, upload, confirm a deadline, ask, open a citation).

### Milestone 6: MCP server

**Goal:** Claude Desktop or any MCP client can query a user's syllabi.

- Python MCP server with two read-only tools: `search_documents(query, course?)` returning cited passages, and `list_deadlines(from_date, to_date)`.
- Authenticate with a personal access token the user creates and can revoke in Settings; scope every call to that user.
- Reuse the same retrieval code as `/ask`; apply the same rate limits.

**Done when:** Claude Desktop, configured with the server, answers "what's due next week?" from a test account, and a revoked token is refused.

### Milestone 7: Evaluation suite

**Goal:** measurable answer and extraction quality, checked on every push.

- Write 5 fictional sample syllabi (no real student or professor data) plus a labelled set: 40 questions with the expected course and page, and every expected deadline.
- Metrics: citation accuracy (cited page matches expected), not-found accuracy on 8 unanswerable questions, extraction precision and recall.
- `make eval` prints a report and fails if citation accuracy drops below 85% or extraction recall below 90%.

**Done when:** `make eval` runs in CI and its results table is committed to the README.

### Milestone 8: Deploy to AWS (serverless)

**Goal:** Syllabi runs in production on AWS Lambda.

- Package the API as a container image; run FastAPI on Lambda with the Mangum adapter behind API Gateway.
- Ingestion worker as a second Lambda triggered by S3 events; DynamoDB table for rate limits; SES for sign-in emails.
- PostgreSQL with pgvector on a managed host (Amazon RDS, or Neon/Supabase to stay low-cost).
- Front end on S3 + CloudFront; all infrastructure written in AWS CDK (Python).
- GitHub Actions with OIDC (no long-lived AWS keys): lint → test → eval → build image → deploy on merge to `main`.

**Done when:** a merge to `main` deploys automatically and the production URL completes the first-session flow.

### Milestone 9: Kubernetes in CI

**Goal:** prove the same image runs on Kubernetes.

- Helm chart in `deploy/helm/`: `api` Deployment, `ingestion-worker` Deployment, PostgreSQL + pgvector StatefulSet, Redis, Services, ConfigMap, Secrets.
- In GitHub Actions: create a `kind` cluster, `helm install`, wait for readiness probes, then run the evaluation suite against the cluster.

**Done when:** every pull request shows a green "k8s-integration" job.

### Milestone 10: Monitoring, hardening, and README

**Goal:** the project is observable, secure, and easy to evaluate.

- Structured JSON logs (request id, route, latency, status; no content). CloudWatch metrics for latency, error rate, ingestion time, and AI tokens used.
- CloudWatch alarms on error rate above 2% for 5 minutes and on monthly AI spend; a dashboard with p50/p95 latency.
- Security pass: dependency scan in CI, OWASP top-10 checklist, verify row-level security, verify deletion removes S3 objects and vectors.
- Load test with k6: 50 virtual users for 2 minutes; record p95 latency and error count.
- README: one-sentence summary, screenshots, architecture diagram, evaluation table, load-test results, privacy section, how to run locally.

**Done when:** the dashboard shows live metrics, the load test finishes with zero 5xx errors, and the README lets a stranger run Syllabi locally in under 10 minutes.

## Resume bullets once finished

- Built a RAG pipeline in Python (FastAPI) with pgvector and the Claude API that answers questions with page-level citations
- Built a tool-calling AI agent that extracts deadlines and grading weights from PDFs into a structured calendar, validated before saving
- Deployed serverless on AWS Lambda and API Gateway with CDK and GitHub Actions; ran integration and eval tests on Kubernetes (kind) in CI
- Wrote an evaluation suite measuring citation accuracy and extraction recall, plus CloudWatch metrics, alarms, and per-user rate limiting

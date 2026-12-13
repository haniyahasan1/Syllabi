# Evaluation suite

Measures how well Syllabi answers questions and finds deadlines. It runs the production code
end to end, with real Claude and Voyage calls:
1. **Ingestion.** Each syllabus is turned into a PDF and goes through upload and ingestion:
   S3, PDF parsing, chunking, embeddings and pgvector.
2. **Extraction.** The deadline agent runs on each syllabus, exactly as it does after a
   student uploads a file.
3. **Questions.** Every question goes through the same code as `/ask`: embedding, a top-5
   index search, Claude, and citation validation.

## The data (`dataset.py`)

Everything is fictional. There are **5 syllabi**, each laid out differently:
- a schedule table;
- prose;
- a week-by-week list with a date that moved;
- a bullet list;
- a mix of prose and a table.

Each one also includes dates that are **not** deadlines: holidays, breaks and optional events.

The labels are:
- **45 expected deadlines** across the 5 syllabi;
- **40 questions**: 32 with an expected course and page, and 8 that no document answers.

## Metrics (`metrics.py`)

| Metric | Definition | Threshold |
|---|---|---|
| Citation accuracy | Answerable questions that were answered with at least one citation on an expected page of the expected course | ≥ 85% |
| Not-found accuracy | Unanswerable questions answered "Not found" | reported |
| Extraction recall | Expected deadlines found: same date, title contains the keywords | ≥ 90% |
| Extraction precision | Extracted deadlines that match an expected one (duplicates count against it) | reported |
| Weight accuracy | Matched deadlines with the right grade weight | reported |

## Running it

```
make eval          # about 3-5 minutes, about $2-3 of Claude usage; exits 1 below a threshold
make eval-readme   # the same, then updates the results table in the main README
```

The eval uses its own database (`syllabi_eval`) and bucket, so dev data is never touched.
Detailed results, including every wrong answer and every missed or extra deadline, are
written to `evals/results/latest.md` and `latest.json`.

`make test` also runs the harness once with offline stand-ins (`run.py --fake`). That run is
free and checks that the pipeline still works, but its scores mean nothing.

In CI (`.github/workflows/eval.yml`), the eval runs when retrieval, prompts, ingestion,
extraction or this folder change, and on demand from the Actions tab. It needs the
`ANTHROPIC_API_KEY` and `VOYAGE_API_KEY` repository secrets.

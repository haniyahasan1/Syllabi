// Ask: a question box with an optional course filter; answers show numbered citations
// that open the PDF at the cited page.

import { Fragment, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { useAsk, useDocuments } from "../api/hooks";
import type { Answer, Citation } from "../api/types";
import { CitationDialog } from "../components/CitationDialog";
import type { CitationTarget } from "../components/CitationDialog";
import { ErrorNotice } from "../components/Notice";

interface Turn {
  id: number;
  question: string;
  answer: Answer;
}

export function AskPage() {
  const documents = useDocuments();
  const ask = useAsk();
  const [question, setQuestion] = useState("");
  const [course, setCourse] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [open, setOpen] = useState<CitationTarget | null>(null);

  const courses = useMemo(
    () => [...new Set((documents.data ?? []).filter((d) => d.status === "ready").map((d) => d.course_name))].sort(),
    [documents.data],
  );

  function submit(e: FormEvent) {
    e.preventDefault();
    const q = question.trim();
    if (!q) return;
    ask.mutate(
      { question: q, course: course || null },
      {
        onSuccess: (answer) => {
          setTurns((t) => [{ id: Date.now(), question: q, answer }, ...t]);
          setQuestion("");
        },
      },
    );
  }

  return (
    <section aria-labelledby="ask-heading">
      <h1 id="ask-heading">Ask</h1>
      <form className="card stack" onSubmit={submit}>
        <label htmlFor="question">Your question</label>
        <textarea
          id="question"
          rows={3}
          maxLength={1000}
          required
          placeholder="e.g. When is the CS 2210 midterm and how much is it worth?"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <label htmlFor="course-filter">Course</label>
        <select id="course-filter" value={course} onChange={(e) => setCourse(e.target.value)}>
          <option value="">All courses</option>
          {courses.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <button type="submit" disabled={ask.isPending}>
          {ask.isPending ? "Finding the answer…" : "Ask"}
        </button>
        <ErrorNotice error={ask.error} rateLimitLabel="You've hit the hourly question limit." />
      </form>

      <ol className="answers" aria-live="polite">
        {turns.map((turn) => (
          <li key={turn.id} className="card">
            <p className="question">{turn.question}</p>
            <AnswerView answer={turn.answer} onOpen={setOpen} />
          </li>
        ))}
      </ol>
      <CitationDialog target={open} onClose={() => setOpen(null)} />
    </section>
  );
}

function toTarget(c: Citation): CitationTarget {
  return { documentId: c.document_id, page: c.page, quote: c.quote, label: `${c.course_name}, page ${c.page}` };
}

export function AnswerView({ answer, onOpen }: { answer: Answer; onOpen: (t: CitationTarget) => void }) {
  if (!answer.found) {
    return (
      <p className="notice notice-info">
        <strong>Not found.</strong> Your documents don't contain an answer to this question.
      </p>
    );
  }
  const byNumber = new Map(answer.citations.map((c) => [c.number, c]));
  // Split "text [1] more [2]" so each marker becomes a button that opens its source.
  const parts = answer.answer.split(/(\[\d+\])/g);
  return (
    <>
      <p className="answer">
        {parts.map((part, i) => {
          const citation = byNumber.get(Number(part.slice(1, -1)));
          if (!/^\[\d+\]$/.test(part) || !citation) return <Fragment key={i}>{part}</Fragment>;
          return (
            <button
              key={i}
              type="button"
              className="cite"
              aria-label={`Source ${citation.number}: ${citation.course_name}, page ${citation.page}`}
              onClick={() => onOpen(toTarget(citation))}
            >
              {citation.number}
            </button>
          );
        })}
      </p>
      <ol className="sources" aria-label="Sources">
        {answer.citations.map((c) => (
          <li key={c.number}>
            <button type="button" className="link" onClick={() => onOpen(toTarget(c))}>
              [{c.number}] {c.course_name}, page {c.page}
            </button>
            <span className="muted small"> “{c.quote}”</span>
          </li>
        ))}
      </ol>
    </>
  );
}

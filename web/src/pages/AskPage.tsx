// Ask Syllabi: a chat-style question box with an optional course filter; answers show
// numbered citations that open the PDF at the cited page.

import { Fragment, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import { useAsk, useDocuments } from "../api/hooks";
import type { Answer, Citation } from "../api/types";
import { CitationDialog } from "../components/CitationDialog";
import type { CitationTarget } from "../components/CitationDialog";
import { Icon } from "../components/Icon";
import { ErrorNotice } from "../components/Notice";

interface Turn {
  id: number;
  question: string;
  answer: Answer;
}

const SUGGESTIONS = ["When is the midterm?", "What are the grading weights?", "What’s the late work policy?"];

export function AskPage() {
  const documents = useDocuments();
  const ask = useAsk();
  const [question, setQuestion] = useState("");
  const [course, setCourse] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [open, setOpen] = useState<CitationTarget | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  const courses = useMemo(
    () => [...new Set((documents.data ?? []).filter((d) => d.status === "ready").map((d) => d.course_name))].sort(),
    [documents.data],
  );

  function send(text: string) {
    const q = text.trim();
    if (!q || ask.isPending) return;
    ask.mutate(
      { question: q, course: course || null },
      {
        onSuccess: (answer) => {
          // Oldest first, like a chat; the newest answer is announced by aria-live.
          setTurns((t) => [...t, { id: Date.now(), question: q, answer }]);
          setQuestion("");
          input.current?.focus();
        },
      },
    );
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    send(question);
  }

  return (
    <section aria-labelledby="ask-heading">
      <div className="page-head">
        <div>
          <h1 id="ask-heading">Ask Syllabi</h1>
          <p className="page-lead muted">Answers come only from your syllabi, with the page each one came from.</p>
        </div>
        <div className="filter">
          <label htmlFor="course-filter" className="sr-only">
            Course
          </label>
          <select id="course-filter" value={course} onChange={(e) => setCourse(e.target.value)}>
            <option value="">All courses</option>
            {courses.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="panel chat">
        {turns.length === 0 && (
          <div className="chat-empty">
            <span className="tile tile-purple tile-large">
              <Icon name="spark" size={27} />
            </span>
            <h2>What would you like to know?</h2>
            <div className="suggestions">
              {SUGGESTIONS.map((prompt) => (
                <button key={prompt} type="button" className="suggestion" onClick={() => send(prompt)} disabled={ask.isPending}>
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}
        <ol className="answers" aria-live="polite">
          {turns.map((turn) => (
            <li key={turn.id} className="turn">
              <p className="question">{turn.question}</p>
              <div className="reply">
                <AnswerView answer={turn.answer} onOpen={setOpen} />
              </div>
            </li>
          ))}
        </ol>
        {ask.isPending && (
          <p className="muted small" role="status">
            Finding the answer…
          </p>
        )}
        <ErrorNotice error={ask.error} rateLimitLabel="You've hit the hourly question limit." />
        <form className="composer" onSubmit={submit}>
          <label htmlFor="question" className="sr-only">
            Your question
          </label>
          <textarea
            id="question"
            ref={input}
            rows={1}
            maxLength={1000}
            required
            placeholder="Ask about a deadline, grade, or policy…"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              // Enter sends, Shift+Enter adds a line, as in most chat boxes.
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send(question);
              }
            }}
          />
          <button type="submit" className="primary send" aria-label="Ask" disabled={ask.isPending}>
            <Icon name="send" size={19} />
          </button>
        </form>
      </div>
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

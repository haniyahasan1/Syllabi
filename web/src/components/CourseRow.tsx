// One syllabus as a row: coloured file tile, course name, file details and live status.
// Overview shows it compact; My syllabi adds the re-run and delete actions.

import { Link } from "react-router";
import { isBusy, useDeleteDocument, useRerunExtraction } from "../api/hooks";
import type { Doc } from "../api/types";
import { courseTone } from "../lib/format";
import { Icon } from "./Icon";
import { ErrorNotice } from "./Notice";

export function statusLine(doc: Doc, deadlineCount: number): { text: string; tone: "busy" | "ok" | "error" } {
  if (doc.status === "processing") return { text: "Processing…", tone: "busy" };
  if (doc.status === "failed") return { text: doc.failure_reason ?? "Processing failed.", tone: "error" };
  switch (doc.extraction_status) {
    case "queued":
    case "running":
      return { text: "Ready · finding deadlines…", tone: "busy" };
    case "done":
      return { text: `Ready · ${deadlineCount} deadline${deadlineCount === 1 ? "" : "s"} found`, tone: "ok" };
    case "failed":
      return { text: doc.extraction_error ?? "Couldn't find deadlines.", tone: "error" };
    default:
      return { text: isBusy(doc) ? "Ready · finding deadlines…" : "Ready", tone: isBusy(doc) ? "busy" : "ok" };
  }
}

function Details({ doc }: { doc: Doc }) {
  return (
    <>
      <span className={`tile tile-${courseTone(doc.course_name)}`}>
        <Icon name="file" size={21} />
      </span>
      <span className="course-text">
        <span className="course-name">{doc.course_name}</span>
        <span className="muted small">
          {doc.filename}
          {doc.page_count ? ` · ${doc.page_count} page${doc.page_count === 1 ? "" : "s"}` : ""}
        </span>
      </span>
    </>
  );
}

/** Compact row for Overview: the whole row links to My syllabi. */
export function CourseLinkRow({ doc, deadlineCount }: { doc: Doc; deadlineCount: number }) {
  const { text, tone } = statusLine(doc, deadlineCount);
  return (
    <li>
      <Link to="/courses" className="course-row">
        <Details doc={doc} />
        <span className={`pill pill-${tone}`}>{tone === "ok" ? "Ready" : tone === "busy" ? "Working…" : "Problem"}</span>
        <span className="sr-only">{text}</span>
        <Icon name="chevron" size={16} />
      </Link>
    </li>
  );
}

/** Full row for My syllabi, with its status sentence and actions. */
export function CourseRow({ doc, deadlineCount }: { doc: Doc; deadlineCount: number }) {
  const remove = useDeleteDocument();
  const rerun = useRerunExtraction();
  const { text, tone } = statusLine(doc, deadlineCount);
  const canRerun = doc.status === "ready" && !["queued", "running"].includes(doc.extraction_status);

  return (
    <li className="course-row course-row-full">
      <Details doc={doc} />
      <span className="course-actions">
        <span className={`status status-${tone}`}>{text}</span>
        <span className="row">
          {canRerun && (
            <button type="button" className="secondary" onClick={() => rerun.mutate(doc.id)} disabled={rerun.isPending}>
              Find deadlines again
            </button>
          )}
          <button
            type="button"
            className="danger"
            disabled={remove.isPending}
            aria-label={`Delete ${doc.course_name}`}
            onClick={() => {
              if (window.confirm(`Delete ${doc.course_name}? Its PDF, search data and deadlines are removed.`)) {
                remove.mutate(doc.id);
              }
            }}
          >
            Delete
          </button>
        </span>
      </span>
      <ErrorNotice error={rerun.error} rateLimitLabel="You can re-run extraction 3 times a day." />
      <ErrorNotice error={remove.error} />
    </li>
  );
}

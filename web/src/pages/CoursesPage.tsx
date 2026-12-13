// Courses: drag-and-drop upload, and one card per syllabus with live status.

import { useMemo, useRef, useState } from "react";
import type { DragEvent, FormEvent } from "react";
import { isBusy, useDeadlines, useDeleteDocument, useDocuments, useRerunExtraction, useUpload } from "../api/hooks";
import type { Doc } from "../api/types";
import { ErrorNotice } from "../components/Notice";

const MAX_BYTES = 10 * 1024 * 1024;

export function CoursesPage() {
  const documents = useDocuments();
  const deadlines = useDeadlines();
  const upload = useUpload();
  const [courseName, setCourseName] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  // Deadlines per document in one pass over the calendar: O(d), not one request per card.
  const counts = useMemo(() => {
    const map = new Map<string, number>();
    for (const d of deadlines.data ?? []) map.set(d.document_id, (map.get(d.document_id) ?? 0) + 1);
    return map;
  }, [deadlines.data]);

  function choose(candidate: File | undefined) {
    setLocalError(null);
    if (!candidate) return;
    if (!candidate.name.toLowerCase().endsWith(".pdf")) return setLocalError("Choose a PDF file.");
    if (candidate.size > MAX_BYTES) return setLocalError("PDFs can be at most 10 MB.");
    setFile(candidate);
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    choose(e.dataTransfer.files[0]);
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return setLocalError("Choose a PDF to upload.");
    upload.mutate(
      { file, courseName: courseName.trim() },
      {
        onSuccess: () => {
          setFile(null);
          setCourseName("");
          if (fileInput.current) fileInput.current.value = "";
        },
      },
    );
  }

  return (
    <section aria-labelledby="courses-heading">
      <h1 id="courses-heading">Courses</h1>

      <form className="card stack" onSubmit={submit} aria-label="Upload a syllabus">
        <label htmlFor="course-name">Course name</label>
        <input
          id="course-name"
          required
          maxLength={200}
          placeholder="e.g. CS 2210"
          value={courseName}
          onChange={(e) => setCourseName(e.target.value)}
        />
        <div
          className={`dropzone${dragging ? " dragging" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
        >
          {/* A real file input inside the drop zone keeps it usable by keyboard and screen readers. */}
          <label htmlFor="file">{file ? file.name : "Drop a PDF here, or choose one"}</label>
          <input
            id="file"
            ref={fileInput}
            type="file"
            accept="application/pdf,.pdf"
            onChange={(e) => choose(e.target.files?.[0])}
          />
          <p className="muted small">PDF, up to 10 MB and 50 pages.</p>
        </div>
        <button type="submit" disabled={upload.isPending}>
          {upload.isPending ? "Uploading…" : "Upload syllabus"}
        </button>
        {localError && (
          <p className="notice notice-error" role="alert">
            {localError}
          </p>
        )}
        <ErrorNotice error={upload.error} rateLimitLabel="You've reached today's upload limit." />
      </form>

      <ErrorNotice error={documents.error} />
      {documents.data?.length === 0 && <p className="muted">No syllabi yet. Upload one to get started.</p>}
      <ul className="cards" aria-live="polite">
        {documents.data?.map((doc) => (
          <CourseCard key={doc.id} doc={doc} deadlineCount={counts.get(doc.id) ?? 0} />
        ))}
      </ul>
    </section>
  );
}

function statusLine(doc: Doc, deadlineCount: number): { text: string; tone: string } {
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

function CourseCard({ doc, deadlineCount }: { doc: Doc; deadlineCount: number }) {
  const remove = useDeleteDocument();
  const rerun = useRerunExtraction();
  const { text, tone } = statusLine(doc, deadlineCount);
  const canRerun = doc.status === "ready" && !["queued", "running"].includes(doc.extraction_status);

  return (
    <li className="card course-card">
      <h2>{doc.course_name}</h2>
      <p className="muted small">
        {doc.filename}
        {doc.page_count ? ` · ${doc.page_count} pages` : ""}
      </p>
      <p className={`status status-${tone}`}>{text}</p>
      <div className="row">
        {canRerun && (
          <button type="button" className="secondary" onClick={() => rerun.mutate(doc.id)} disabled={rerun.isPending}>
            Find deadlines again
          </button>
        )}
        <button
          type="button"
          className="danger"
          disabled={remove.isPending}
          onClick={() => {
            if (window.confirm(`Delete ${doc.course_name}? Its PDF, search data and deadlines are removed.`)) {
              remove.mutate(doc.id);
            }
          }}
        >
          Delete
        </button>
      </div>
      <ErrorNotice error={rerun.error} rateLimitLabel="You can re-run extraction 3 times a day." />
      <ErrorNotice error={remove.error} />
    </li>
  );
}

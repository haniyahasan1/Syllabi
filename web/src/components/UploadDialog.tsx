// "Upload a syllabus" pop-up, opened from the top bar, Overview or My syllabi. Uses <dialog>,
// which traps focus, closes on Escape and returns focus to the button that opened it.

import { useEffect, useRef, useState } from "react";
import type { DragEvent, FormEvent } from "react";
import { useNavigate } from "react-router";
import { useUpload } from "../api/hooks";
import { Icon } from "./Icon";
import { ErrorNotice } from "./Notice";

const MAX_BYTES = 10 * 1024 * 1024;

export function UploadDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const upload = useUpload();
  const navigate = useNavigate();
  const [courseName, setCourseName] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      // jsdom (tests) lacks showModal; the open attribute is the closest stand-in.
      if (dialog.showModal) dialog.showModal();
      else dialog.setAttribute("open", "");
    }
    if (!open && dialog.open) dialog.close();
  }, [open]);

  function reset() {
    setFile(null);
    setCourseName("");
    setLocalError(null);
    upload.reset();
    if (fileInput.current) fileInput.current.value = "";
  }

  function close() {
    reset();
    onClose();
  }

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
          close();
          navigate("/courses"); // where its Processing -> Ready status is shown
        },
      },
    );
  }

  return (
    <dialog
      ref={ref}
      className="modal"
      aria-labelledby="upload-title"
      onClose={close}
      // A click on the backdrop lands on the <dialog> itself, never on its contents.
      onClick={(e) => e.target === e.currentTarget && close()}
    >
      <div className="modal-body">
        <div className="modal-head">
          <h2 id="upload-title">Upload a syllabus</h2>
          <button type="button" className="icon-button" onClick={close} aria-label="Close">
            <Icon name="close" />
          </button>
        </div>
        <p className="muted small">Syllabi reads the PDF, finds every deadline and makes it searchable.</p>
        <form className="stack" onSubmit={submit}>
          <div
            className={`dropzone${dragging ? " dragging" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <Icon name="upload" />
            {/* A real file input inside the drop zone keeps it usable by keyboard and screen readers. */}
            <label htmlFor="file">{file ? file.name : "Choose a PDF or drop it here"}</label>
            <input
              id="file"
              ref={fileInput}
              type="file"
              accept="application/pdf,.pdf"
              onChange={(e) => choose(e.target.files?.[0])}
            />
            <p className="muted small">PDF, up to 10 MB and 50 pages.</p>
          </div>
          <label htmlFor="course-name">Course name</label>
          <input
            id="course-name"
            required
            maxLength={200}
            placeholder="e.g. PSYC 201"
            value={courseName}
            onChange={(e) => setCourseName(e.target.value)}
          />
          {localError && (
            <p className="notice notice-error" role="alert">
              {localError}
            </p>
          )}
          <ErrorNotice error={upload.error} rateLimitLabel="You've reached today's upload limit." />
          <button type="submit" className="primary" disabled={upload.isPending}>
            <Icon name="plus" size={17} />
            {upload.isPending ? "Uploading…" : "Add syllabus"}
          </button>
        </form>
      </div>
    </dialog>
  );
}

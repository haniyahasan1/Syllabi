// My syllabi: every uploaded syllabus with its live status (Processing -> Ready -> deadlines
// found), re-run and delete. Uploading happens in the shell's pop-up.

import { useMemo } from "react";
import { useDeadlines, useDocuments } from "../api/hooks";
import { CourseRow } from "../components/CourseRow";
import { Icon } from "../components/Icon";
import { useShell } from "../components/Layout";
import { ErrorNotice } from "../components/Notice";

export function CoursesPage() {
  const { openUpload } = useShell();
  const documents = useDocuments();
  const deadlines = useDeadlines();

  // Deadlines per document in one pass over the calendar: O(d), not one request per row.
  const counts = useMemo(() => {
    const map = new Map<string, number>();
    for (const d of deadlines.data ?? []) map.set(d.document_id, (map.get(d.document_id) ?? 0) + 1);
    return map;
  }, [deadlines.data]);

  return (
    <section aria-labelledby="courses-heading">
      <h1 id="courses-heading">My syllabi</h1>
      <p className="page-lead muted">Each syllabus is read once: its deadlines go to your calendar and its pages become searchable.</p>

      <ErrorNotice error={documents.error} />
      {documents.data?.length === 0 && <p className="panel empty">No syllabi yet. Upload one to get started.</p>}
      {(documents.data?.length ?? 0) > 0 && (
        <ul className="panel rows narrow" aria-live="polite">
          {documents.data?.map((doc) => (
            <CourseRow key={doc.id} doc={doc} deadlineCount={counts.get(doc.id) ?? 0} />
          ))}
        </ul>
      )}
      <button type="button" className="primary spaced" onClick={openUpload}>
        <Icon name="plus" size={17} />
        Add a syllabus
      </button>
    </section>
  );
}

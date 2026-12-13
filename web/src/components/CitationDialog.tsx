// Modal that shows a citation's PDF page. Uses <dialog>, which traps focus, closes on
// Escape and returns focus to the button that opened it.

import { Suspense, lazy, useEffect, useRef } from "react";

const PdfViewer = lazy(() => import("./PdfViewer"));

export interface CitationTarget {
  documentId: string;
  page: number;
  quote: string;
  label: string;
}

export function CitationDialog({ target, onClose }: { target: CitationTarget | null; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (target && !dialog.open) dialog.showModal?.();
    if (!target && dialog.open) dialog.close();
  }, [target]);

  return (
    <dialog ref={ref} className="citation-dialog" aria-label={target?.label ?? "Citation"} onClose={onClose}>
      {target && (
        <>
          <div className="row spread">
            <h2>{target.label}</h2>
            <button type="button" className="secondary" onClick={onClose}>
              Close
            </button>
          </div>
          <Suspense fallback={<p role="status">Loading viewer…</p>}>
            <PdfViewer documentId={target.documentId} page={target.page} quote={target.quote} />
          </Suspense>
        </>
      )}
    </dialog>
  );
}

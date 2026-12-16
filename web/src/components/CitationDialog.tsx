// Modal that shows a citation's PDF page. Uses <dialog>, which traps focus, closes on
// Escape and returns focus to the button that opened it.

import { Component, Suspense, lazy, useEffect, useRef, useState } from "react";
import type { ErrorInfo, ReactNode } from "react";
import { fetchPdfUrl } from "../api/hooks";

const PdfViewer = lazy(() => import("./PdfViewer"));

export interface CitationTarget {
  documentId: string;
  page: number;
  quote: string;
  label: string;
}

/**
 * Catches a viewer crash (e.g. pdf.js needing a newer browser) so it stays inside the
 * dialog instead of replacing the whole page with React Router's error screen.
 */
class ViewerBoundary extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  componentDidCatch(error: unknown, _info: ErrorInfo): void {
    // Only the error's type goes to the console: no document text, no question text.
    console.warn("PDF viewer failed:", error instanceof Error ? error.name : "unknown error");
  }

  render(): ReactNode {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

/** Plan B: a link that opens the PDF in the browser's own viewer, which every browser has. */
function ViewerFallback({ documentId, page }: { documentId: string; page: number }) {
  const [url, setUrl] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    // Fetched up front (not on click) so Safari's pop-up blocker allows the new tab.
    fetchPdfUrl(documentId)
      .then((u) => active && setUrl(u))
      .catch(() => active && setUrl(null));
    return () => {
      active = false;
    };
  }, [documentId]);

  return (
    <div role="alert">
      <p>Sorry, we can't show this PDF here in this browser.</p>
      {url && (
        // "#page=N" makes most built-in PDF viewers jump straight to the cited page.
        <a href={`${url}#page=${page}`} target="_blank" rel="noopener noreferrer">
          Open the PDF (page {page})
        </a>
      )}
    </div>
  );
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
          {/* key: a new citation gets a fresh boundary, so one failure doesn't stick. */}
          <ViewerBoundary
            key={`${target.documentId}:${target.page}`}
            fallback={<ViewerFallback documentId={target.documentId} page={target.page} />}
          >
            <Suspense fallback={<p role="status">Loading viewer…</p>}>
              <PdfViewer documentId={target.documentId} page={target.page} quote={target.quote} />
            </Suspense>
          </ViewerBoundary>
        </>
      )}
    </dialog>
  );
}

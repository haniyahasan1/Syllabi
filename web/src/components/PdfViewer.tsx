// Renders one page of a PDF with the cited passage highlighted. Loaded lazily (React.lazy)
// so pdf.js only downloads when a student actually opens a citation.

import { useEffect, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import "react-pdf/dist/Page/AnnotationLayer.css";
import { fetchPdfUrl } from "../api/hooks";
import { findHighlightRanges, renderItem } from "../lib/highlight";
import type { Ranges } from "../lib/highlight";

// Must be set in the same module that renders <Document> (react-pdf docs).
// The legacy build (see vite.config.ts) supports older Safari; worker and library must match.
pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/legacy/build/pdf.worker.min.mjs", import.meta.url).toString();

interface Props {
  documentId: string;
  page: number;
  quote: string;
}

export default function PdfViewer({ documentId, page, quote }: Props) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pageCount, setPageCount] = useState<number | null>(null);
  const [current, setCurrent] = useState(page);
  const [ranges, setRanges] = useState<Ranges>(new Map());

  useEffect(() => {
    let active = true;
    // A fresh 5-minute link each time the viewer opens.
    fetchPdfUrl(documentId)
      .then((u) => active && setUrl(u))
      .catch(() => active && setError("This PDF couldn't be opened."));
    return () => {
      active = false;
    };
  }, [documentId]);

  useEffect(() => setCurrent(page), [page]);

  if (error) return <p className="notice notice-error" role="alert">{error}</p>;
  if (!url) return <p role="status">Opening PDF…</p>;

  return (
    <div className="pdf-viewer">
      <div className="row">
        <button type="button" className="secondary" disabled={current <= 1} onClick={() => setCurrent((p) => p - 1)}>
          Previous page
        </button>
        <span aria-live="polite">
          Page {current}
          {pageCount ? ` of ${pageCount}` : ""}
        </span>
        <button
          type="button"
          className="secondary"
          disabled={pageCount !== null && current >= pageCount}
          onClick={() => setCurrent((p) => p + 1)}
        >
          Next page
        </button>
      </div>
      <Document file={url} onLoadSuccess={(pdf) => setPageCount(pdf.numPages)} loading={<p role="status">Loading PDF…</p>}>
        <Page
          pageNumber={current}
          width={640}
          // Once the page's text is known, locate the quote (only on the cited page).
          onGetTextSuccess={({ items }) =>
            setRanges(
              current === page ? findHighlightRanges(items.map((it) => ("str" in it ? it.str : "")), quote) : new Map(),
            )
          }
          customTextRenderer={({ str, itemIndex }) => renderItem(str, ranges.get(itemIndex))}
        />
      </Document>
    </div>
  );
}

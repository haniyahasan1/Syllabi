// Overview (home): the welcome banner, the first three syllabi and the next three
// deadlines, from the Syllabi Figma template but with the student's real data.

import { useMemo, useState } from "react";
import { Link } from "react-router";
import { useDeadlines, useDocuments } from "../api/hooks";
import type { Deadline } from "../api/types";
import { CitationDialog } from "../components/CitationDialog";
import type { CitationTarget } from "../components/CitationDialog";
import { CourseLinkRow } from "../components/CourseRow";
import { HeroArt } from "../components/HeroArt";
import { Icon } from "../components/Icon";
import { useShell } from "../components/Layout";
import { ErrorNotice } from "../components/Notice";
import { countWithinDays, todayIso, upcomingDeadlines } from "../lib/calendar";
import { courseTone, shortMonth } from "../lib/format";

export function OverviewPage() {
  const { openUpload } = useShell();
  const documents = useDocuments();
  const deadlines = useDeadlines();
  const [open, setOpen] = useState<CitationTarget | null>(null);
  const today = todayIso();
  const docs = documents.data ?? [];
  const items = useMemo(() => deadlines.data ?? [], [deadlines.data]);

  // Deadlines per document in one pass: O(d), not one request per row.
  const counts = useMemo(() => {
    const map = new Map<string, number>();
    for (const d of items) map.set(d.document_id, (map.get(d.document_id) ?? 0) + 1);
    return map;
  }, [items]);
  const upcoming = useMemo(() => upcomingDeadlines(items, today, 3), [items, today]);
  const nextWeek = countWithinDays(items, today, 7);

  return (
    <>
      <section className="hero" aria-labelledby="hero-heading">
        <HeroArt />
        <div className="hero-text">
          <p className="eyebrow">
            <Icon name="spark" size={17} /> Your academic workspace
          </p>
          <h1 id="hero-heading">
            Your semester,
            <br />
            <span className="hero-accent">sorted.</span>
          </h1>
          <p className="hero-lead">Every syllabus, deadline, and answer you need. All in one place.</p>
          <Link to="/ask" className="hero-button">
            <Icon name="spark" size={17} />
            Ask Syllabi
            <Icon name="arrow" size={16} />
          </Link>
        </div>
      </section>

      <div className="overview-grid">
        <section aria-labelledby="overview-syllabi">
          <div className="section-head">
            <div className="row">
              <h2 id="overview-syllabi">My syllabi</h2>
              <span className="count">{docs.length}</span>
            </div>
            <Link to="/courses" className="text-link">
              View all <Icon name="arrow" size={15} />
            </Link>
          </div>
          <ErrorNotice error={documents.error} />
          {documents.isSuccess && docs.length === 0 ? (
            <p className="panel empty">No syllabi yet. Upload one to get started.</p>
          ) : (
            <ul className="panel rows">
              {docs.slice(0, 3).map((doc) => (
                <CourseLinkRow key={doc.id} doc={doc} deadlineCount={counts.get(doc.id) ?? 0} />
              ))}
            </ul>
          )}
          <button type="button" className="add-button" onClick={openUpload}>
            <Icon name="plus" size={17} />
            Add a syllabus
          </button>
        </section>

        <section aria-labelledby="overview-deadlines">
          <div className="section-head">
            <h2 id="overview-deadlines">Upcoming deadlines</h2>
            <Link to="/calendar" className="text-link">
              Calendar <Icon name="arrow" size={15} />
            </Link>
          </div>
          <ErrorNotice error={deadlines.error} />
          <div className="panel deadlines-panel">
            {upcoming.length === 0 ? (
              <p className="empty">No upcoming deadlines.</p>
            ) : (
              <ul className="rows">
                {upcoming.map((d) => (
                  <UpcomingRow key={d.id} deadline={d} onOpen={setOpen} />
                ))}
              </ul>
            )}
            <p className="panel-foot muted small">
              <Icon name="clock" size={15} />
              Next 7 days · {nextWeek} deadline{nextWeek === 1 ? "" : "s"}
            </p>
          </div>
        </section>
      </div>

      <div className="ask-banner">
        <div className="row">
          <span className="tile tile-purple">
            <Icon name="spark" size={21} />
          </span>
          <div>
            <p className="ask-banner-title">Wondering what’s on the midterm?</p>
            <p className="muted small">Ask a question and jump straight to the page it came from.</p>
          </div>
        </div>
        <Link to="/ask" className="text-link">
          Try asking <Icon name="arrow" size={16} />
        </Link>
      </div>
      <CitationDialog target={open} onClose={() => setOpen(null)} />
    </>
  );
}

function UpcomingRow({ deadline: d, onOpen }: { deadline: Deadline; onOpen: (t: CitationTarget) => void }) {
  return (
    <li className="deadline-row">
      <span className={`date-tile tile-${courseTone(d.course_name)}`} aria-hidden="true">
        <span className="date-tile-month">{shortMonth(d.due_date)}</span>
        <span className="date-tile-day">{Number(d.due_date.slice(8, 10))}</span>
      </span>
      <div className="deadline-text">
        <h3>{d.title}</h3>
        <p className="muted small">
          {d.course_name}
          {d.weight_percent !== null ? ` · ${d.weight_percent}%` : ""}
        </p>
      </div>
      <button
        type="button"
        className="icon-button"
        aria-label={`Open ${d.title} in ${d.course_name}, page ${d.page}`}
        onClick={() =>
          onOpen({ documentId: d.document_id, page: d.page, quote: "", label: `${d.course_name}, page ${d.page}` })
        }
      >
        <Icon name="chevron" size={15} />
      </button>
    </li>
  );
}

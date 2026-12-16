// Calendar: a month view and a list of every deadline. Extracted items start Unconfirmed;
// low-confidence ones are amber. Confirm, edit or delete them; export to .ics.

import { useMemo, useState } from "react";
import type { FormEvent } from "react";
import { downloadFile } from "../api/client";
import { useDeadlines, useDeleteDeadline, useUpdateDeadline } from "../api/hooks";
import type { Deadline } from "../api/types";
import { CitationDialog } from "../components/CitationDialog";
import type { CitationTarget } from "../components/CitationDialog";
import { Icon } from "../components/Icon";
import { ErrorNotice } from "../components/Notice";
import { groupByDate, monthGrid } from "../lib/calendar";
import { formatDate, monthName } from "../lib/format";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function tone(d: Deadline): string {
  if (d.status === "confirmed") return "confirmed";
  return d.needs_review ? "review" : "unconfirmed";
}

export function CalendarPage() {
  const deadlines = useDeadlines();
  const items = useMemo(() => deadlines.data ?? [], [deadlines.data]);
  const byDate = useMemo(() => groupByDate(items), [items]);
  // Start on the month of the next upcoming deadline (or today's month).
  const [month, setMonth] = useState<{ year: number; month0: number } | null>(null);
  const [open, setOpen] = useState<CitationTarget | null>(null);
  const [exportError, setExportError] = useState<unknown>(null);

  const today = new Date();
  const todayIso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
  const firstUpcoming = items.find((d) => d.due_date >= todayIso) ?? items[0];
  const shown = month ??
    (firstUpcoming
      ? { year: Number(firstUpcoming.due_date.slice(0, 4)), month0: Number(firstUpcoming.due_date.slice(5, 7)) - 1 }
      : { year: today.getFullYear(), month0: today.getMonth() });
  const weeks = monthGrid(shown.year, shown.month0);
  const review = items.filter((d) => d.needs_review).length;
  const unconfirmed = items.filter((d) => d.status === "unconfirmed").length;

  function step(delta: number) {
    const date = new Date(shown.year, shown.month0 + delta, 1);
    setMonth({ year: date.getFullYear(), month0: date.getMonth() });
  }

  return (
    <section aria-labelledby="calendar-heading">
      <div className="page-head">
        <div>
          <h1 id="calendar-heading">Calendar</h1>
          <p className="page-lead muted">Every assignment, exam and quiz found in your syllabi.</p>
        </div>
        <button
          type="button"
          className="secondary"
          disabled={items.length === 0}
          onClick={() => {
            setExportError(null);
            downloadFile("/deadlines/export.ics", "syllabi-deadlines.ics").catch(setExportError);
          }}
        >
          Export to .ics
        </button>
      </div>
      <ErrorNotice error={exportError} />
      <ErrorNotice error={deadlines.error} />
      {unconfirmed > 0 && (
        <p className="notice notice-info" role="status">
          {unconfirmed} deadline{unconfirmed === 1 ? "" : "s"} to review
          {review > 0 ? `, ${review} flagged as unsure` : ""}. Check each one against its source page.
        </p>
      )}

      <div className="panel month-panel">
        <div className="month-head">
          <h2 aria-live="polite">
            {monthName(shown.month0)} {shown.year}
          </h2>
          <div className="row">
            <button type="button" className="icon-button" onClick={() => step(-1)} aria-label="Previous month">
              <Icon name="back" />
            </button>
            <button
              type="button"
              className="ghost"
              onClick={() => setMonth({ year: today.getFullYear(), month0: today.getMonth() })}
            >
              Today
            </button>
            <button type="button" className="icon-button" onClick={() => step(1)} aria-label="Next month">
              <Icon name="chevron" />
            </button>
          </div>
        </div>
        <table className="month">
          <thead>
            <tr>
              {WEEKDAYS.map((w) => (
                <th key={w} scope="col">
                  {w}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {weeks.map((week) => (
              <tr key={week[0]?.iso}>
                {week.map((cell) => (
                  <td
                    key={cell.iso}
                    className={[cell.inMonth ? "" : "outside", cell.iso === todayIso ? "today" : ""].join(" ").trim() || undefined}
                  >
                    <span className="day">{cell.day}</span>
                    {(byDate.get(cell.iso) ?? []).map((d) => (
                      <span key={d.id} className={`chip chip-${tone(d)}`} title={`${d.course_name}: ${d.title}`}>
                        {d.title}
                      </span>
                    ))}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2 className="list-heading">All deadlines</h2>
      {items.length === 0 && <p className="muted">No deadlines yet. They appear here after you upload a syllabus.</p>}
      <ul className="deadline-list">
        {items.map((d) => (
          <DeadlineRow
            key={d.id}
            deadline={d}
            onOpenSource={() =>
              setOpen({ documentId: d.document_id, page: d.page, quote: "", label: `${d.course_name}, page ${d.page}` })
            }
          />
        ))}
      </ul>
      <CitationDialog target={open} onClose={() => setOpen(null)} />
    </section>
  );
}

function DeadlineRow({ deadline: d, onOpenSource }: { deadline: Deadline; onOpenSource: () => void }) {
  const update = useUpdateDeadline();
  const remove = useDeleteDeadline();
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(d.title);
  const [due, setDue] = useState(d.due_date);
  const [weight, setWeight] = useState(d.weight_percent?.toString() ?? "");

  function save(e: FormEvent) {
    e.preventDefault();
    update.mutate(
      { id: d.id, changes: { title, due_date: due, weight_percent: weight === "" ? null : Number(weight) } },
      { onSuccess: () => setEditing(false) },
    );
  }

  const fieldId = (name: string) => `${name}-${d.id}`;
  return (
    <li className={`card deadline deadline-${tone(d)}`}>
      {editing ? (
        <form className="stack" onSubmit={save} aria-label={`Edit ${d.title}`}>
          <label htmlFor={fieldId("title")}>Title</label>
          <input id={fieldId("title")} required maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} />
          <label htmlFor={fieldId("due")}>Due date</label>
          <input id={fieldId("due")} type="date" required value={due} onChange={(e) => setDue(e.target.value)} />
          <label htmlFor={fieldId("weight")}>Weight (% of final grade, optional)</label>
          <input
            id={fieldId("weight")}
            type="number"
            min={0}
            max={100}
            step="0.01"
            value={weight}
            onChange={(e) => setWeight(e.target.value)}
          />
          <div className="row">
            <button type="submit" className="primary" disabled={update.isPending}>
              Save
            </button>
            <button type="button" className="secondary" onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <>
          <div className="row spread">
            <div>
              <h3>{d.title}</h3>
              <p className="muted small">
                {d.course_name} · {formatDate(d.due_date)}
                {d.weight_percent !== null ? ` · ${d.weight_percent}%` : ""} ·{" "}
                <button type="button" className="link" onClick={onOpenSource}>
                  page {d.page}
                </button>
              </p>
            </div>
            <span className={`badge badge-${tone(d)}`}>
              {d.status === "confirmed" ? "Confirmed" : d.needs_review ? "Unsure: check this" : "Unconfirmed"}
            </span>
          </div>
          <div className="row">
            {d.status === "unconfirmed" && (
              <button
                type="button"
                className="primary"
                onClick={() => update.mutate({ id: d.id, changes: { status: "confirmed" } })}
                disabled={update.isPending}
                aria-label={`Confirm ${d.title}`}
              >
                Confirm
              </button>
            )}
            <button type="button" className="secondary" onClick={() => setEditing(true)} aria-label={`Edit ${d.title}`}>
              Edit
            </button>
            <button
              type="button"
              className="danger"
              disabled={remove.isPending}
              onClick={() => window.confirm(`Delete "${d.title}"?`) && remove.mutate(d.id)}
              aria-label={`Delete ${d.title}`}
            >
              Delete
            </button>
          </div>
        </>
      )}
      <ErrorNotice error={update.error} />
      <ErrorNotice error={remove.error} />
    </li>
  );
}

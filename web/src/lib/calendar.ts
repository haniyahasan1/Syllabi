// Month-grid maths for the calendar, on plain "YYYY-MM-DD" strings (no time zones).

export interface DayCell {
  iso: string;
  day: number;
  inMonth: boolean;
}

const pad = (n: number) => String(n).padStart(2, "0");

export function isoDate(year: number, month0: number, day: number): string {
  return `${year}-${pad(month0 + 1)}-${pad(day)}`;
}

/** Weeks (Sunday first) covering the month, padded with neighbouring days. O(42). */
export function monthGrid(year: number, month0: number): DayCell[][] {
  const firstWeekday = new Date(year, month0, 1).getDay();
  const start = new Date(year, month0, 1 - firstWeekday);
  const weeks: DayCell[][] = [];
  const cursor = new Date(start);
  do {
    const week: DayCell[] = [];
    for (let i = 0; i < 7; i++) {
      week.push({
        iso: isoDate(cursor.getFullYear(), cursor.getMonth(), cursor.getDate()),
        day: cursor.getDate(),
        inMonth: cursor.getMonth() === month0,
      });
      cursor.setDate(cursor.getDate() + 1);
    }
    weeks.push(week);
  } while (cursor.getMonth() === month0);
  return weeks;
}

/** Group items by date in one pass: O(n), so each day cell is an O(1) lookup. */
export function groupByDate<T extends { due_date: string }>(items: T[]): Map<string, T[]> {
  const byDate = new Map<string, T[]>();
  for (const item of items) {
    const list = byDate.get(item.due_date);
    if (list) list.push(item);
    else byDate.set(item.due_date, [item]);
  }
  return byDate;
}

/** Today as "YYYY-MM-DD" in the student's own time zone. */
export function todayIso(now = new Date()): string {
  return isoDate(now.getFullYear(), now.getMonth(), now.getDate());
}

/** "2027-01-30" + 3 -> "2027-02-02". Built from local parts, so no time-zone drift. */
export function addDays(iso: string, days: number): string {
  const [year, month, day] = iso.split("-").map(Number);
  const date = new Date(year ?? 1970, (month ?? 1) - 1, (day ?? 1) + days);
  return isoDate(date.getFullYear(), date.getMonth(), date.getDate());
}

/** Deadlines due today or later, soonest first, at most `limit`. O(n log n) for the sort.
 * ISO dates compare correctly as plain strings. */
export function upcomingDeadlines<T extends { due_date: string }>(items: T[], today: string, limit: number): T[] {
  return items
    .filter((d) => d.due_date >= today)
    .sort((a, b) => a.due_date.localeCompare(b.due_date))
    .slice(0, limit);
}

/** How many deadlines fall from today through the next `days` days. O(n). */
export function countWithinDays<T extends { due_date: string }>(items: T[], today: string, days: number): number {
  const last = addDays(today, days);
  return items.filter((d) => d.due_date >= today && d.due_date <= last).length;
}

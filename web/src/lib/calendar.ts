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

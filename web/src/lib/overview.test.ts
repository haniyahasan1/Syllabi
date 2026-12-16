import { addDays, countWithinDays, upcomingDeadlines } from "./calendar";
import { courseTone, maskEmail, shortMonth, termName } from "./format";

const item = (id: string, due_date: string) => ({ id, due_date });

describe("upcomingDeadlines", () => {
  it("keeps today and later, soonest first, up to the limit", () => {
    const items = [item("late", "2027-03-20"), item("past", "2027-03-01"), item("today", "2027-03-05"), item("soon", "2027-03-07")];
    expect(upcomingDeadlines(items, "2027-03-05", 2).map((d) => d.id)).toEqual(["today", "soon"]);
  });

  it("returns nothing when every deadline has passed", () => {
    expect(upcomingDeadlines([item("past", "2026-01-01")], "2027-03-05", 3)).toEqual([]);
  });
});

describe("countWithinDays", () => {
  it("counts deadlines from today through the next N days", () => {
    const items = [item("a", "2027-03-05"), item("b", "2027-03-12"), item("c", "2027-03-13"), item("d", "2027-03-04")];
    expect(countWithinDays(items, "2027-03-05", 7)).toBe(2);
  });
});

describe("addDays", () => {
  it("crosses month and year ends on plain dates", () => {
    expect(addDays("2027-01-30", 3)).toBe("2027-02-02");
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
  });
});

describe("display helpers", () => {
  it("gives each course one of three colours, the same every time", () => {
    const tone = courseTone("PSYC 201");
    expect(["purple", "green", "orange"]).toContain(tone);
    expect(courseTone("PSYC 201")).toBe(tone);
  });

  it("hides most of an email address", () => {
    expect(maskEmail("maya@example.edu")).toBe("m***@example.edu");
  });

  it("names the term and short month", () => {
    expect(termName(new Date(2027, 1, 10))).toBe("Spring 2027");
    expect(termName(new Date(2027, 6, 10))).toBe("Summer 2027");
    expect(termName(new Date(2027, 9, 10))).toBe("Fall 2027");
    expect(shortMonth("2027-03-05")).toBe("Mar");
  });
});

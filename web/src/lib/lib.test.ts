import { groupByDate, monthGrid } from "./calendar";
import { formatDate, retryText } from "./format";
import { escapeHtml, findHighlightRanges, renderItem } from "./highlight";

describe("retryText", () => {
  it("turns Retry-After seconds into friendly text", () => {
    expect(retryText(1)).toBe("Try again in 1 second.");
    expect(retryText(45)).toBe("Try again in 45 seconds.");
    expect(retryText(700)).toBe("Try again in 12 minutes.");
    expect(retryText(3600 * 5)).toBe("Try again in 5 hours.");
    expect(retryText(null)).toBe("Please try again later.");
  });
});

describe("formatDate", () => {
  it("never shifts the day across time zones", () => {
    expect(formatDate("2027-03-03")).toBe("March 3, 2027");
    expect(formatDate("2027-01-01")).toBe("January 1, 2027");
  });
});

describe("monthGrid", () => {
  it("covers the month in whole Sunday-first weeks", () => {
    const weeks = monthGrid(2027, 1); // February 2027 starts on a Monday
    expect(weeks).toHaveLength(4 + 1);
    expect(weeks[0]?.[0]).toEqual({ iso: "2027-01-31", day: 31, inMonth: false });
    expect(weeks[0]?.[1]).toEqual({ iso: "2027-02-01", day: 1, inMonth: true });
    expect(weeks.flat().filter((c) => c.inMonth)).toHaveLength(28);
    expect(weeks.every((w) => w.length === 7)).toBe(true);
  });

  it("groups deadlines by date", () => {
    const byDate = groupByDate([
      { id: "a", due_date: "2027-03-03" },
      { id: "b", due_date: "2027-03-03" },
      { id: "c", due_date: "2027-04-28" },
    ]);
    expect(byDate.get("2027-03-03")?.map((d) => d.id)).toEqual(["a", "b"]);
    expect(byDate.get("2027-01-01")).toBeUndefined();
  });
});

describe("PDF highlighting", () => {
  // How a PDF text layer splits text: one item per wrapped line.
  const lines = [
    "PSYC 1010 Introduction to Psychology. Essay 1 is due on",
    "January 2, 2027. The midterm exam is on January 22, 2027 in the main",
    "lecture hall. Office hours are on Tuesdays.",
  ];

  it("finds a quote that starts and ends in the middle of lines", () => {
    const ranges = findHighlightRanges(lines, "The midterm exam is on   January 22, 2027 in the main lecture hall.");
    expect([...ranges.keys()]).toEqual([1, 2]);
    const [s1, e1] = ranges.get(1)!;
    expect(lines[1]!.slice(s1, e1)).toBe("The midterm exam is on January 22, 2027 in the main");
    const [s2, e2] = ranges.get(2)!;
    expect(lines[2]!.slice(s2, e2)).toBe("lecture hall.");
  });

  it("ignores case and finds nothing for text that isn't on the page", () => {
    expect(findHighlightRanges(lines, "THE MIDTERM EXAM").size).toBe(1);
    expect(findHighlightRanges(lines, "final exam").size).toBe(0);
    expect(findHighlightRanges(lines, "on").size).toBe(0); // too short to be meaningful
  });

  it("wraps only the matched part of an item", () => {
    expect(renderItem("Essay 1 is due on", [0, 7])).toBe('<mark class="pdf-highlight">Essay 1</mark> is due on');
    expect(renderItem("plain", undefined)).toBe("plain");
  });

  it("escapes HTML so PDF text can't inject markup", () => {
    expect(escapeHtml('<img src=x onerror="alert(1)">')).toBe("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;");
    expect(renderItem("<b>hi</b> there", [0, 9])).toBe('<mark class="pdf-highlight">&lt;b&gt;hi&lt;/b&gt;</mark> there');
  });
});

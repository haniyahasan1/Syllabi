// Small display helpers shared by several screens.

/** "Try again in 12 minutes", from a Retry-After value in seconds. */
export function retryText(seconds: number | null): string {
  if (seconds === null) return "Please try again later.";
  if (seconds < 60) return `Try again in ${seconds} second${seconds === 1 ? "" : "s"}.`;
  const minutes = Math.ceil(seconds / 60);
  if (minutes < 60) return `Try again in ${minutes} minute${minutes === 1 ? "" : "s"}.`;
  const hours = Math.ceil(minutes / 60);
  return `Try again in ${hours} hour${hours === 1 ? "" : "s"}.`;
}

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

/** "2027-03-03" -> "March 3, 2027". Parsed by hand: new Date("2027-03-03") is UTC
 * midnight, which shows as March 2 in time zones west of UTC. */
export function formatDate(iso: string): string {
  const [year, month, day] = iso.split("-").map(Number);
  return `${MONTHS[(month ?? 1) - 1]} ${day}, ${year}`;
}

export function monthName(month0: number): string {
  return MONTHS[month0] ?? "";
}

/** An ISO timestamp as a local calendar date, e.g. "March 3, 2027". */
export function formatTimestamp(iso: string): string {
  return new Date(iso).toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });
}

export type CourseTone = "purple" | "green" | "orange";
const TONES: CourseTone[] = ["purple", "green", "orange"];

/** A stable colour per course name, so a course looks the same on every screen. O(name length). */
export function courseTone(courseName: string): CourseTone {
  let hash = 0;
  for (const ch of courseName) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return TONES[hash % TONES.length] ?? "purple";
}

/** "maya@example.edu" -> "m***@example.edu": enough to recognise, not enough to read off a screen. */
export function maskEmail(email: string): string {
  const [local = "", domain = ""] = email.split("@");
  return `${local.slice(0, 1)}***@${domain}`;
}

/** "Spring 2027" (Jan–May), "Summer 2027" (Jun–Aug) or "Fall 2027" (Sep–Dec). */
export function termName(now = new Date()): string {
  const m = now.getMonth();
  return `${m < 5 ? "Spring" : m < 8 ? "Summer" : "Fall"} ${now.getFullYear()}`;
}

/** "2027-03-05" -> "Mar". */
export function shortMonth(iso: string): string {
  return monthName(Number(iso.slice(5, 7)) - 1).slice(0, 3);
}

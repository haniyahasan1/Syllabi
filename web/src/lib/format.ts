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

import { NO_FILTERS, toQuery, type Filters } from "@/features/feedback/api";

type Period = { from_day: string; to_day: string };
type Share = { part: number; whole: number };

export function percent(part: number, whole: number): string {
  return `${Math.round((100 * part) / whole)}%`;
}

/** "That is 30%. In the 7 days before, it was 50% (5 of 10)." */
export function compareShares(now: Share, before: Share, days: number): string {
  const share = `That is ${percent(now.part, now.whole)}.`;
  if (before.whole === 0) return `${share} ${daysBefore(days)}, there was no feedback.`;
  const old = `${before.part} of ${before.whole}`;
  return `${share} ${daysBefore(days)}, it was ${percent(before.part, before.whole)} (${old}).`;
}

export function daysBefore(days: number): string {
  return days === 1 ? "On the day before" : `In the ${days} days before`;
}

/** The API sends days like "2026-12-29". They are already days of the restaurant. */
export function showDay(day: string, month: "short" | "long" = "short"): string {
  const options = { day: "numeric", month, timeZone: "UTC" } as const;
  return new Intl.DateTimeFormat("en-IN", options).format(new Date(day));
}

/** "21 to 27 December", or "28 Dec to 3 Jan" when the month changes in between. */
export function showWeek(
  { from_day, to_day }: Period,
  month: "short" | "long" = "short",
): string {
  const sameMonth = from_day.slice(0, 7) === to_day.slice(0, 7);
  const start = sameMonth ? String(Number(from_day.slice(8))) : showDay(from_day, month);
  return `${start} to ${showDay(to_day, month)}`;
}

/** The address of the list that shows exactly the feedbacks behind a number. */
export function linkToProof({ from_day, to_day }: Period, wanted: Partial<Filters>): string {
  const filters: Filters = { ...NO_FILTERS, status: "done", ...wanted, from_day, to_day };
  return `/dashboard/feedback?${toQuery(filters)}`;
}

/** "1 to 15 December 2026". An owner can ask about last year, so here the year is needed. */
export function showPeriod({ from_day, to_day }: Period): string {
  const [firstYear, year] = [from_day.slice(0, 4), to_day.slice(0, 4)];
  const end = `${showDay(to_day, "long")} ${year}`;
  if (from_day === to_day) return end;
  if (firstYear !== year) return `${showDay(from_day, "long")} ${firstYear} to ${end}`;
  return `${showWeek({ from_day, to_day }, "long")} ${year}`;
}

export function countDays({ from_day, to_day }: Period): number {
  return (Date.parse(to_day) - Date.parse(from_day)) / 86_400_000 + 1;
}

import { NO_FILTERS, type Filters } from "@/features/feedback/api";
import type { Counts } from "./api";

export function percent(part: number, whole: number): string {
  return `${Math.round((100 * part) / whole)}%`;
}

/** The API sends days like "2026-12-29". They are already days of the restaurant. */
export function showDay(day: string, month: "short" | "long" = "short"): string {
  const options = { day: "numeric", month, timeZone: "UTC" } as const;
  return new Intl.DateTimeFormat("en-IN", options).format(new Date(day));
}

/** "21 to 27 December", or "28 Dec to 3 Jan" when the month changes in between. */
export function showWeek(
  { from_day, to_day }: { from_day: string; to_day: string },
  month: "short" | "long" = "short",
): string {
  const sameMonth = from_day.slice(0, 7) === to_day.slice(0, 7);
  const start = sameMonth ? String(Number(from_day.slice(8))) : showDay(from_day, month);
  return `${start} to ${showDay(to_day, month)}`;
}

/** The address of the list that shows exactly the feedbacks behind a number. */
export function linkToProof(period: Counts, wanted: Partial<Filters>): string {
  const { from_day, to_day } = period;
  const filters = { ...NO_FILTERS, status: "done", ...wanted, from_day, to_day };
  const chosen = Object.entries(filters).filter(([, value]) => value);
  return `/dashboard/feedback?${new URLSearchParams(chosen)}`;
}

"use client";

import { useAiToday } from "./api";

/** Says why new feedback is missing today. If we can't find out, the page works without it. */
export function LimitNote() {
  const today = useAiToday().data;
  if (!today?.limit_reached) return null;
  return (
    <p role="status" className="mb-8 max-w-[70ch] rounded-lg border border-primary/40 bg-primary/10 p-5">
      <strong>The AI has reached its limit for today.</strong> {whatWaits(today.waiting)}
    </p>
  );
}

function whatWaits(count: number): string {
  if (count === 0) return "New recordings are safe. They are read after midnight.";
  if (count === 1) return "1 recording is safe and waits. It is read after midnight.";
  return `${count} recordings are safe and wait. They are read after midnight.`;
}

import { useQuery } from "@tanstack/react-query";
import { getFeedbackPage, NO_FILTERS, type Filters } from "@/features/feedback/api";
import { callApi, sendJson, type Schemas } from "@/lib/api/client";

export type Correction = Schemas["FeedbackAnalysis"];

export const NEEDS_HELP: Filters = { ...NO_FILTERS, status: "needs_review" };

const LOOK_AGAIN_MS = 60_000;

export function sendCorrection(feedbackId: string, correction: Correction) {
  const path = `/feedback/${encodeURIComponent(feedbackId)}/review`;
  return callApi<Schemas["ReviewAnswer"]>(path, { ...sendJson(correction), method: "PUT" });
}

/** How many need help, like "3". One page is enough to know it, so more than that is "20+". */
export function useWaitingCount() {
  return useQuery({
    queryKey: ["feedback", "waiting"],
    queryFn: () => getFeedbackPage(NEEDS_HELP, null),
    select: ({ items, next_cursor }) => `${items.length}${next_cursor ? "+" : ""}`,
    refetchInterval: LOOK_AGAIN_MS,
  });
}

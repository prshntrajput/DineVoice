import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { Category } from "@/features/feedback/api";
import { callApi, type Schemas } from "@/lib/api/client";

export type Summary = Schemas["Summary"];
export type Counts = Schemas["Counts"];
export type Topic = Schemas["Topic"];
export type TrendDay = Schemas["TrendDay"];

const LOOK_AGAIN_MS = 60_000;

// The old numbers stay until the new ones are here, so the page does not jump.
const CALM = { refetchInterval: LOOK_AGAIN_MS, placeholderData: keepPreviousData };

export function useSummary(days: number) {
  return useQuery({
    queryKey: ["feedback", "summary", days],
    queryFn: () => callApi<Summary>(`/analytics/summary?days=${days}`),
    ...CALM,
  });
}

export function useTrend(days: number, category: Category | "") {
  const query = new URLSearchParams({ days: String(days) });
  if (category) query.set("category", category);
  return useQuery({
    queryKey: ["feedback", "trend", days, category],
    queryFn: () => callApi<Schemas["Trend"]>(`/analytics/trend?${query}`),
    ...CALM,
  });
}

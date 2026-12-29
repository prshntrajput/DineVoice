import { useQuery } from "@tanstack/react-query";
import { callApi, type Schemas } from "@/lib/api/client";

export type ReportInList = Schemas["ReportInList"];
export type WeeklyReport = Schemas["WeeklyReport"];
export type TopicInReport = Schemas["TopicInReport"];

const LOOK_AGAIN_MS = 60_000;

export function useReports() {
  return useQuery({
    queryKey: ["reports"],
    queryFn: () => callApi<ReportInList[]>("/reports"),
  });
}

export function useReport(id: string) {
  return useQuery({
    queryKey: ["reports", id],
    queryFn: () => callApi<WeeklyReport>(`/reports/${encodeURIComponent(id)}`),
    // The numbers are ready first. The words of the AI can come at any moment.
    refetchInterval: ({ state }) =>
      state.data?.words_status === "waiting" ? LOOK_AGAIN_MS : false,
  });
}

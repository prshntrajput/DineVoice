import { callApi, type Schemas } from "@/lib/api/client";

export type FeedbackPage = Schemas["FeedbackPage"];
export type FeedbackInList = Schemas["FeedbackInList"];
export type FeedbackDetail = Schemas["FeedbackDetail"];
export type Point = Schemas["PointInDetail"];
export type Category = Point["category"];
export type Sentiment = Point["sentiment"];
export type Status = FeedbackDetail["status"];

/** The names are the same as in our API. An empty text or list means: not chosen. */
export type Filters = {
  status: Status | "";
  category: Category[];
  sentiment: Sentiment | "";
  /** Exact topics, like "coffee". The home page and the assistant link to them. */
  aspect: string[];
  from_day: string;
  to_day: string;
};

export const NO_FILTERS: Filters = {
  status: "",
  category: [],
  sentiment: "",
  aspect: [],
  from_day: "",
  to_day: "",
};

/** Only what is chosen. A list repeats its name: "aspect=coffee&aspect=tea". */
export function toQuery(filters: Partial<Filters>): URLSearchParams {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(filters)) {
    for (const one of [value].flat()) if (one) query.append(name, one);
  }
  return query;
}

export function getFeedbackPage(filters: Filters, cursor: string | null): Promise<FeedbackPage> {
  const query = toQuery(filters);
  if (cursor) query.set("cursor", cursor);
  return callApi<FeedbackPage>(`/feedback?${query}`);
}

export function getFeedback(id: string): Promise<FeedbackDetail> {
  return callApi<FeedbackDetail>(`/feedback/${encodeURIComponent(id)}`);
}

export function tryAgain(id: string): Promise<Schemas["ReviewAnswer"]> {
  return callApi(`/feedback/${encodeURIComponent(id)}/retry`, { method: "POST" });
}

export function deleteFeedback(id: string): Promise<void> {
  return callApi<void>(`/feedback/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function getAudioLink(id: string): Promise<Schemas["AudioLink"]> {
  return callApi<Schemas["AudioLink"]>(`/feedback/${encodeURIComponent(id)}/audio`);
}

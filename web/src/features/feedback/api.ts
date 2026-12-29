import { callApi, type Schemas } from "@/lib/api/client";

export type FeedbackPage = Schemas["FeedbackPage"];
export type FeedbackInList = Schemas["FeedbackInList"];
export type FeedbackDetail = Schemas["FeedbackDetail"];
export type Point = Schemas["PointInDetail"];
export type Category = Point["category"];
export type Sentiment = Point["sentiment"];
export type Status = FeedbackDetail["status"];

/** The names are the same as in our API. An empty text means: not chosen. */
export type Filters = {
  status: Status | "";
  category: Category | "";
  sentiment: Sentiment | "";
  /** An exact topic, like "coffee". The home page links to it. */
  aspect: string;
  from_day: string;
  to_day: string;
};

export const NO_FILTERS: Filters = {
  status: "",
  category: "",
  sentiment: "",
  aspect: "",
  from_day: "",
  to_day: "",
};

export function getFeedbackPage(filters: Filters, cursor: string | null): Promise<FeedbackPage> {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries({ ...filters, cursor })) {
    if (value) query.set(name, value);
  }
  return callApi<FeedbackPage>(`/feedback?${query}`);
}

export function getFeedback(id: string): Promise<FeedbackDetail> {
  return callApi<FeedbackDetail>(`/feedback/${encodeURIComponent(id)}`);
}

export function getAudioLink(id: string): Promise<Schemas["AudioLink"]> {
  return callApi<Schemas["AudioLink"]>(`/feedback/${encodeURIComponent(id)}/audio`);
}

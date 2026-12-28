import { callApi, sendJson, type Schemas } from "@/lib/api/client";

export type Tablet = Schemas["ThisTablet"];

const SAVED_TABLET = "dinevoice-tablet";

/** Asks who this tablet is. The answer also keeps its cookie alive. */
export async function getThisTablet(): Promise<Tablet> {
  const tablet = await callApi<Tablet>("/devices/me");
  localStorage.setItem(SAVED_TABLET, JSON.stringify(tablet));
  return tablet;
}

/** What we knew the last time. So a customer can speak even when our API is not there. */
export function getSavedTablet(): Tablet | null {
  const saved = localStorage.getItem(SAVED_TABLET);
  return saved ? (JSON.parse(saved) as Tablet) : null;
}

export async function pairTablet(code: string): Promise<void> {
  await callApi<Tablet>("/devices/pair", sendJson({ code }));
}

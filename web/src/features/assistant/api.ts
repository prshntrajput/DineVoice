import { callApi, sendJson, type Schemas } from "@/lib/api/client";

export type Answer = Schemas["Answer"];
export type Numbers = Schemas["Numbers"];

// Our API gives up after 50 seconds. We wait a little longer, so its message can reach us.
const LONGEST_WAIT_MS = 60_000;

export function askAssistant(question: Schemas["Question"]): Promise<Answer> {
  return callApi<Answer>("/assistant/ask", {
    ...sendJson(question),
    signal: AbortSignal.timeout(LONGEST_WAIT_MS),
  });
}

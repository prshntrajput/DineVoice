import type { components } from "./schema";

export type Schemas = components["schemas"];

/** What went wrong. Code "offline" means that we never got an answer from our API. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
  ) {
    super(code);
  }
}

const TIMEOUT_MS = 30_000;

/** Calls our API and gives back the JSON answer. Every problem becomes an ApiError. */
export async function callApi<Answer>(path: string, options: RequestInit = {}): Promise<Answer> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      signal: AbortSignal.timeout(TIMEOUT_MS),
      ...options,
    });
  } catch {
    throw new ApiError(0, "offline");
  }
  if (!response.ok) {
    throw new ApiError(response.status, await readErrorCode(response));
  }
  return (response.status === 204 ? undefined : await response.json()) as Answer;
}

export function sendJson(body: unknown): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

/** A proxy in between can answer with a page of HTML. That one has no code of ours. */
async function readErrorCode(response: Response): Promise<string> {
  try {
    const answer = (await response.json()) as Schemas["ErrorAnswer"];
    return answer.error.code;
  } catch {
    return "unknown";
  }
}

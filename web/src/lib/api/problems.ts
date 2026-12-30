import { ApiError } from "./client";

/** What a person can do about it. The codes come from our API. */
const PROBLEMS: Record<string, string> = {
  offline: "No connection. Check your internet, then try again.",
  wrong_login: "Email or password is wrong.",
  wrong_password: "The old password is wrong.",
  rate_limited: "Too many tries. Wait a minute, then try again.",
  limits_unavailable: "This does not work right now. Try again in a few minutes.",
  assistant_unavailable:
    "The assistant can't answer right now. Try again in a few minutes. All other pages still work.",
  daily_limit: "The AI has reached its limit for today. It works again after midnight.",
  ai_busy: "The AI has too much to do right now. Wait a minute, then try again.",
  only_owner: "Only the owner can do this.",
  email_taken: "This email already has an account.",
  already_reviewed: "Someone else has already finished this one.",
  tablet_not_found: "This tablet was already removed. Load the page again.",
  manager_not_found: "This manager was already removed. Load the page again.",
  feedback_not_found: "This feedback does not exist.",
  not_failed: "The AI is already reading this one, or has finished it.",
  report_not_found: "This report does not exist.",
  audio_deleted: "The recording was deleted. We keep it for 30 days.",
  evidence_not_in_transcript: "The customer's words must be copied exactly from the text.",
  not_in_english: "Write the topic and the sentence in English letters.",
  empty_text: "Fill in every field.",
  bad_input: "Something is missing or too long. Check the fields.",
};

export function problemText(error: unknown): string {
  return textFor(error instanceof ApiError ? error.code : "unknown");
}

/** For a problem that we find ourselves, before we ask our API. */
export function textFor(code: string): string {
  return PROBLEMS[code] ?? "That did not work. Try again in a moment.";
}

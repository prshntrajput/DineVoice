import type { Page, Route } from "@playwright/test";
import type { Schemas } from "../src/lib/api/client";

type Detail = Schemas["FeedbackDetail"];

// The emoji is here on purpose: JavaScript counts it as two characters, and our API as one.
const WORDS = "😀 Service अच्छी थी, but Coffee ठंडी थी!";

function place(quote: string): [number, number] {
  const start = Array.from(WORDS.slice(0, WORDS.indexOf(quote))).length;
  return [start, start + Array.from(quote).length];
}

export const COFFEE: Detail = {
  id: "aaaaaaaa-0000-0000-0000-000000000001",
  created_at: "2026-12-20T19:00:00Z", // half past midnight in India, so it is the 21st there
  status: "done",
  tablet: "Table 1",
  summary: "Good service, but cold coffee.",
  audio_seconds: 12.4,
  has_audio: true,
  transcript: WORDS,
  points: [
    {
      id: "p1",
      category: "drink_quality",
      aspect: "coffee",
      sentiment: "negative",
      observation: "The coffee was cold.",
      evidence: "coffee ठंडी थी",
      source: "ai",
      place: place("Coffee ठंडी थी"),
    },
    {
      id: "p2",
      category: "service",
      aspect: "service",
      sentiment: "positive",
      observation: "The service was good.",
      evidence: "service अच्छी थी",
      source: "human",
      place: place("Service अच्छी थी"),
    },
  ],
};

/** The owner's side of our API, made up. It remembers what the page sent. */
export class FakeDashboard {
  loggedIn = true;
  feedback: Detail[] = [COFFEE];
  /** Every request, like "GET /feedback?sentiment=negative". */
  asked: string[] = [];

  static async start(page: Page): Promise<FakeDashboard> {
    const api = new FakeDashboard();
    await page.route("**/api/v1/**", (route) => api.answer(route));
    return api;
  }

  private async answer(route: Route): Promise<void> {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace("/api/v1", "");
    const call = `${request.method()} ${path}`;
    this.asked.push(call + url.search);

    if (call === "POST /auth/login") {
      const { password } = request.postDataJSON() as { password: string };
      if (password !== "right password") return refuse(route, 401, "wrong_login");
      this.loggedIn = true;
    }
    if (call === "POST /auth/logout") {
      this.loggedIn = false;
      return route.fulfill({ status: 204 });
    }
    if (!this.loggedIn) return refuse(route, 401, "not_logged_in");
    if (path.startsWith("/auth/")) {
      return route.fulfill({
        json: { email: "owner@example.com", role: "owner", restaurant: "Test Cafe" },
      });
    }
    if (call === "GET /restaurant") {
      return route.fulfill({
        json: { name: "Test Cafe", timezone: "Asia/Kolkata", menu_words: [] },
      });
    }
    if (call === "GET /feedback") return route.fulfill({ json: this.list(url.searchParams) });
    if (path.endsWith("/audio")) {
      return route.fulfill({ json: { url: "/made-up-recording" } });
    }
    const found = this.feedback.find(({ id }) => path === `/feedback/${id}`);
    return found ? route.fulfill({ json: found }) : refuse(route, 404, "feedback_not_found");
  }

  /** Two on each page. The cursor is simply the place in the list. */
  private list(query: URLSearchParams): Schemas["FeedbackPage"] {
    const status = query.get("status");
    const start = Number(query.get("cursor") ?? 0);
    const all = this.feedback.filter((one) => !status || one.status === status);
    return {
      items: all.slice(start, start + 2),
      next_cursor: start + 2 < all.length ? String(start + 2) : null,
    };
  }
}

function refuse(route: Route, status: number, code: string): Promise<void> {
  return route.fulfill({ status, json: { error: { code, message: "", request_id: "" } } });
}

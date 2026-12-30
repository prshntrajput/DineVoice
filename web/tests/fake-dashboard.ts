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

function counts(from_day: string, to_day: string, numbers: number[]): Schemas["Counts"] {
  const [feedbacks, with_complaint, with_praise] = numbers;
  return { from_day, to_day, feedbacks, with_complaint, with_praise };
}

export const NUMBERS: Schemas["Summary"] = {
  now: counts("2026-12-15", "2026-12-21", [20, 6, 14]),
  before: counts("2026-12-08", "2026-12-14", [10, 5, 4]),
  not_read: 0,
  complaints: [
    { name: "coffee", now: 3, before: 1 },
    { name: "waiting time for the bill", now: 1, before: 0 },
  ],
  praise: [{ name: "paneer tikka", now: 9, before: 2 }],
};

const COLD_COFFEE = {
  feedback_id: COFFEE.id,
  created_at: COFFEE.created_at,
  observation: "The coffee was cold.",
  evidence: "coffee ठंडी थी",
};

export const REPORT: Schemas["WeeklyReport"] = {
  id: "bbbbbbbb-0000-0000-0000-000000000001",
  created_at: "2026-12-28T00:30:00Z",
  now: counts("2026-12-21", "2026-12-27", [20, 12, 9]),
  before: counts("2026-12-14", "2026-12-20", [18, 5, 8]),
  not_read: 0,
  words_status: "done",
  overall: "12 of 20 customers had a complaint. They liked the paneer tikka most.",
  complaints: [
    {
      name: "coffee",
      now: 6,
      before: 4,
      sentence: "Customers reported cold or weak coffee.",
      examples: [
        COLD_COFFEE,
        { ...COLD_COFFEE, feedback_id: "f2", observation: "It was weak.", evidence: "फीकी coffee" },
      ],
    },
    { name: "waiting time for the bill", now: 3, before: 0, sentence: "They waited.", examples: [] },
  ],
  praise: [
    {
      name: "paneer tikka",
      now: 5,
      before: 5,
      sentence: "Customers liked the taste.",
      examples: [{ ...COLD_COFFEE, feedback_id: "f3", observation: "Tasty.", evidence: "मज़ा आ गया" }],
    },
  ],
};

const COUNTED: Schemas["Numbers"] = {
  show: "count",
  sentiment: "negative",
  categories: [],
  topics: ["coffee", "filter coffee"],
  now: { from_day: "2026-11-22", to_day: "2026-12-21", matching: 6, feedbacks: 20 },
  before: { from_day: "2026-10-23", to_day: "2026-11-21", matching: 5, feedbacks: 10 },
  not_read: 0,
  top_topics: [],
  by_category: [],
  by_day: [],
};

/** "How many complained about the coffee, and why?" */
export const ANSWER: Schemas["Answer"] & { numbers: Schemas["Numbers"] } = {
  outcome: "answered",
  from_day: "2026-11-22",
  to_day: "2026-12-21",
  numbers: COUNTED,
  could_not_count: false,
  no_reasons: false,
  points: [
    { text: "Customers said that the coffee was cold.", sources: [1, 2] },
    { text: "A customer said that the coffee was weak.", sources: [3] },
  ],
  sources: [
    { ...COLD_COFFEE, evidence: "coffee ठंडी थी" },
    { ...COLD_COFFEE, feedback_id: "f2", evidence: "एकदम ठंडी coffee" },
    { ...COLD_COFFEE, feedback_id: "f3", observation: "It was weak.", evidence: "फीकी coffee" },
  ].map(({ created_at, ...said }, place) => ({
    ...said,
    number: place + 1,
    feedback_at: created_at,
    sentiment: "negative",
    aspect: "coffee",
  })),
};

export const COST: Schemas["AiCost"] = {
  rupees_today: 12.4,
  rupees_per_day: 200,
  from_day: "2026-12-01",
  to_day: "2026-12-21",
  rupees: 1310.5,
  feedbacks: 240,
  steps: [
    { step: "transcription", calls: 243, failed: 3, rupees: 1200 },
    { step: "extraction", calls: 251, failed: 0, rupees: 110.4 },
    { step: "assistant_answer", calls: 2, failed: 0, rupees: 0.1 },
    { step: "search_question", calls: 2, failed: 0, rupees: 0 },
  ],
};

/** The AI gave up on this one, so it has only the customer's words. */
export function unread(id: string): Detail {
  return { ...COFFEE, id, status: "needs_review", summary: null, points: [] };
}

/** The owner's side of our API, made up. It remembers what the page sent. */
export class FakeDashboard {
  loggedIn = true;
  role: Schemas["Me"]["role"] = "owner";
  feedback: Detail[] = [COFFEE];
  tablets: Schemas["Tablet"][] = [{ id: "t1", name: "Table 1", status: "paired" }];
  managers: Schemas["Manager"][] = [{ id: "m1", email: "asha@example.com" }];
  menuWords = ["ghee", "kadhi"];
  numbers = NUMBERS;
  reports: Schemas["WeeklyReport"][] = [REPORT];
  aiToday: Schemas["AiToday"] = { limit_reached: false, waiting: 0 };
  cost = COST;
  storageWorks = true;
  /** What the assistant says next: an answer, or the code of a problem. */
  answers: (Partial<Schemas["Answer"]> | string)[] = [ANSWER];
  questions: Schemas["Question"][] = [];
  /** Every request, like "GET /feedback?sentiment=negative". */
  asked: string[] = [];
  /** The last thing that a form sent. */
  sent: unknown = null;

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
    if (request.postData()) this.sent = request.postDataJSON();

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
    if (call === "POST /auth/password") {
      const { old_password } = this.sent as Schemas["PasswordChange"];
      if (old_password !== "right password") return refuse(route, 422, "wrong_password");
      return route.fulfill({ status: 204 });
    }
    if (path.startsWith("/auth/")) {
      return route.fulfill({
        json: { email: "owner@example.com", role: this.role, restaurant: "Test Cafe" },
      });
    }
    if (path.startsWith("/devices") || path.startsWith("/managers")) {
      if (this.role !== "owner") return refuse(route, 403, "only_owner");
      return path.startsWith("/devices") ? this.aboutTablets(route) : this.aboutManagers(route);
    }
    if (call === "GET /restaurant") {
      return route.fulfill({
        json: { name: "Test Cafe", timezone: "Asia/Kolkata", menu_words: this.menuWords },
      });
    }
    if (call === "PUT /restaurant/menu-words") {
      this.menuWords = (this.sent as Schemas["MenuWords"]).words;
      return route.fulfill({ status: 204 });
    }
    if (call === "GET /analytics/summary") return route.fulfill({ json: this.numbers });
    if (call === "GET /analytics/trend") return route.fulfill({ json: trend(url.searchParams) });
    if (call === "POST /assistant/ask") return this.answerQuestion(route);
    if (path.startsWith("/reports")) return this.aboutReports(route, path.split("/")[2]);
    if (path.endsWith("/review")) return this.review(route, path.split("/")[2]);
    if (call === "GET /feedback") return route.fulfill({ json: this.list(url.searchParams) });
    if (path === "/usage/today") return route.fulfill({ json: this.aiToday });
    if (path === "/usage") {
      if (this.role !== "owner") return refuse(route, 403, "only_owner");
      return route.fulfill({ json: this.cost });
    }
    if (path.endsWith("/retry")) return this.retry(route, path.split("/")[2]);
    if (request.method() === "DELETE") return this.delete(route, path.split("/")[2]);
    if (path.endsWith("/audio")) {
      // Recordings come from another address than our pages, and the browser must allow it.
      return route.fulfill({ json: { url: "http://localhost:8333/made-up-recording" } });
    }
    const found = this.feedback.find(({ id }) => path === `/feedback/${id}`);
    return found ? route.fulfill({ json: found }) : refuse(route, 404, "feedback_not_found");
  }

  private answerQuestion(route: Route): Promise<void> {
    this.questions.push(this.sent as Schemas["Question"]);
    const next = this.answers.shift() ?? ANSWER;
    if (typeof next === "string") return refuse(route, next === "rate_limited" ? 429 : 503, next);
    return route.fulfill({ json: { ...ANSWER, ...next } });
  }

  private review(route: Route, id: string): Promise<void> {
    const { summary, observations } = this.sent as Schemas["FeedbackAnalysis"];
    const one = this.feedback.find((feedback) => feedback.id === id);
    if (one?.status !== "needs_review") return refuse(route, 409, "already_reviewed");
    if (!observations.every(({ evidence }) => one.transcript.includes(evidence))) {
      return refuse(route, 422, "evidence_not_in_transcript");
    }
    one.status = "done";
    one.summary = summary;
    one.points = observations.map((point, n) => ({
      ...point,
      id: `new${n}`,
      source: "human",
      place: null,
    }));
    return route.fulfill({ json: { feedback_id: id, status: "queued" } });
  }

  private retry(route: Route, id: string): Promise<void> {
    const one = this.feedback.find((feedback) => feedback.id === id);
    if (one?.status !== "failed") return refuse(route, 409, "not_failed");
    one.status = "queued";
    return route.fulfill({ json: { feedback_id: id, status: "queued" } });
  }

  private delete(route: Route, id: string): Promise<void> {
    if (this.role !== "owner") return refuse(route, 403, "only_owner");
    if (!this.storageWorks) return refuse(route, 503, "storage_unavailable");
    this.feedback = this.feedback.filter((feedback) => feedback.id !== id);
    return route.fulfill({ status: 204 });
  }

  private aboutTablets(route: Route): Promise<void> {
    const method = route.request().method();
    if (method === "POST") {
      const { name } = this.sent as Schemas["NewTablet"];
      this.tablets.push({ id: "t2", name, status: "waiting" });
      return route.fulfill({
        status: 201,
        json: { id: "t2", code: "5HXM-QNPV", works_for_minutes: 10 },
      });
    }
    if (method === "DELETE") {
      this.tablets = this.tablets.filter(({ id }) => !route.request().url().endsWith(id));
      return route.fulfill({ status: 204 });
    }
    return route.fulfill({ json: this.tablets });
  }

  private aboutManagers(route: Route): Promise<void> {
    const method = route.request().method();
    if (method === "POST") {
      const { email } = this.sent as Schemas["NewManager"];
      if (this.managers.some((one) => one.email === email)) return refuse(route, 409, "email_taken");
      this.managers.push({ id: "m2", email });
      return route.fulfill({ status: 201, json: { id: "m2", email } });
    }
    if (method === "DELETE") {
      this.managers = this.managers.filter(({ id }) => !route.request().url().endsWith(id));
      return route.fulfill({ status: 204 });
    }
    return route.fulfill({ json: this.managers });
  }

  private aboutReports(route: Route, id?: string): Promise<void> {
    if (!id) {
      const list = this.reports.map(({ id, now }) => ({ id, ...now }));
      return route.fulfill({ json: list });
    }
    const found = this.reports.find((report) => report.id === id);
    return found ? route.fulfill({ json: found }) : refuse(route, 404, "report_not_found");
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

/** The last day is 21 December: 5 feedbacks, 2 with a complaint. Every third day is quiet. */
function trend(query: URLSearchParams): Schemas["Trend"] {
  const length = Number(query.get("days"));
  const days = Array.from({ length }, (_, n) => {
    const ago = length - 1 - n;
    const day = new Date(Date.UTC(2026, 11, 21 - ago)).toISOString().slice(0, 10);
    const feedbacks = ago % 3 === 2 ? 0 : 5 + (ago % 4);
    const with_complaint = feedbacks && !query.has("category") ? 2 + (ago % 2) : 0;
    return { day, feedbacks, with_complaint };
  });
  return { days };
}

function refuse(route: Route, status: number, code: string): Promise<void> {
  return route.fulfill({ status, json: { error: { code, message: "", request_id: "" } } });
}

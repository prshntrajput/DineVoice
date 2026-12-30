import { expect, test, type Page } from "@playwright/test";
import type { Schemas } from "../src/lib/api/client";
import { ANSWER, FakeDashboard } from "./fake-dashboard";

type Answer = Schemas["Answer"];

const NOTHING: Partial<Answer> = { numbers: null, points: [], sources: [] };
const { numbers } = ANSWER;

async function open(page: Page, ...answers: FakeDashboard["answers"]) {
  const api = await FakeDashboard.start(page);
  api.answers = answers;
  await page.goto("/dashboard/ask");
  return api;
}

async function ask(page: Page, question: string) {
  await page.getByLabel("Your question").fill(question);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByRole("heading", { name: question })).toBeVisible();
}

/** The part of the page with this question and its answer. */
const turn = (page: Page, question: string) =>
  page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: question }) });

test("a question gets a number and reasons, each with its proof", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  await page.goto("/dashboard");
  await page.getByRole("link", { name: "Ask", exact: true }).click();
  await ask(page, "How many complained about the coffee, and why?");

  const answer = turn(page, "How many complained about the coffee, and why?");
  await expect(answer.getByText("22 November to 21 December 2026")).toBeVisible();
  await expect(
    answer.getByText("6 of 20 customers complained about coffee or filter coffee"),
  ).toBeVisible();
  await expect(
    answer.getByText("That is 30%. In the 30 days before, it was 50% (5 of 10)."),
  ).toBeVisible();
  await expect(answer.getByRole("heading", { name: "written by AI" })).toBeVisible();

  const cold = answer.getByRole("listitem").filter({ hasText: "that the coffee was cold" });
  await expect(cold.getByRole("link")).toHaveText([/coffee ठंडी थी/, /एकदम ठंडी coffee/]);
  await expect(page.getByLabel("Your question")).toHaveValue("");
  expect(api.questions[0].question).toBe("How many complained about the coffee, and why?");
});

test("the number leads to exactly these feedbacks", async ({ page }) => {
  const api = await open(page);
  await ask(page, "How many?");
  await page.getByRole("link", { name: "6 of 20" }).click();
  await expect(page.getByText("Only about coffee, filter coffee.")).toBeVisible();
  const wanted = "status=done&sentiment=negative&aspect=coffee&aspect=filter+coffee";
  const days = "from_day=2026-11-22&to_day=2026-12-21";
  await expect.poll(() => api.asked).toContain(`GET /feedback?${wanted}&${days}`);
});

test("after a look at the proof, the conversation goes on", async ({ page }) => {
  const api = await open(page);
  await ask(page, "Why the coffee?");
  await page.getByRole("link", { name: "“coffee ठंडी थी”" }).click();
  await expect(page.getByRole("heading", { name: "What the customer said" })).toBeVisible();

  await page.goBack();
  await expect(page.getByText("Customers said that the coffee was cold.")).toBeVisible();
  await ask(page, "and last month?");
  await expect(page.getByText("Customers said that the coffee was cold.")).toHaveCount(2);
  expect(api.questions[1].conversation_id).toBe(api.questions[0].conversation_id);

  await page.getByRole("button", { name: "New conversation" }).click();
  await expect(page.getByText("Customers said that the coffee was cold.")).toHaveCount(0);
  await page.getByRole("button", { name: "Why are people unhappy?" }).click();
  await expect(page.getByText("Customers said that the coffee was cold.")).toBeVisible();
  expect(api.questions[2].question).toBe("Why are people unhappy?");
  expect(api.questions[2].conversation_id).not.toBe(api.questions[0].conversation_id);
});

test("the next person at this computer does not see the conversation", async ({ page }) => {
  await open(page);
  await ask(page, "Why the coffee?");
  await expect(page.getByText("Customers said that the coffee was cold.")).toBeVisible();
  await page.getByRole("button", { name: "Log out" }).click();
  await page.getByLabel("Email").fill("manager@example.com");
  await page.getByLabel("Password").fill("right password");
  await page.getByRole("button", { name: "Log in" }).click();
  await page.getByRole("link", { name: "Ask", exact: true }).click();
  await expect(page.getByRole("heading", { name: "For example" })).toBeVisible();
  await expect(page.getByText("Why the coffee?")).toHaveCount(0);
});

test("topics, areas and days", async ({ page }) => {
  const plain = { ...NOTHING, outcome: "answered" as const };
  const top_topics = [
    { name: "paneer tikka", now: 9, before: 2 },
    { name: "lassi", now: 4, before: 0 },
  ];
  const by_category = [{ name: "waiting_time" as const, now: 3 }];
  const by_day = [
    { day: "2026-12-20", feedbacks: 4, matching: 1 },
    { day: "2026-12-21", feedbacks: 5, matching: 3 },
  ];
  const everything = { ...numbers, topics: [], sentiment: null };
  const api = await open(
    page,
    {
      ...plain,
      numbers: { ...everything, show: "top_topics", sentiment: "positive", top_topics },
    },
    { ...plain, numbers: { ...numbers, topics: [], show: "by_category", by_category } },
    { ...plain, numbers: { ...numbers, topics: [], show: "by_day", by_day } },
    { ...plain, numbers: { ...everything, now: { ...numbers.now, matching: 20 }, before: { ...numbers.before!, matching: 10 } } },
  );

  await ask(page, "What do they like?");
  const liked = turn(page, "What do they like?");
  await expect(liked.getByText("6 of 20 customers said something good")).toBeVisible();
  await expect(
    liked.getByRole("link", { name: "paneer tikka 9 of 20 2 of 10 in the time before" }),
  ).toBeVisible();

  await ask(page, "Which area?");
  await turn(page, "Which area?").getByRole("link", { name: "Waiting time 3 of 20" }).click();
  await expect(page.getByLabel("About")).toHaveValue("waiting_time");
  await expect
    .poll(() => api.asked.filter((call) => call.includes("category=waiting_time")))
    .toHaveLength(1);
  await page.goBack();

  await ask(page, "Which day?");
  const days = turn(page, "Which day?");
  await expect(days.getByText("The most on 21 December: 3 of 5.")).toBeVisible();
  await days.getByText("Show as a table").click();
  await expect(days.getByRole("row", { name: "21 Dec 5 3" })).toBeVisible();

  await ask(page, "How many were here?");
  const all = turn(page, "How many were here?");
  await expect(all.getByText("20 customers gave feedback")).toBeVisible();
  await expect(all.getByText("In the 30 days before, it was 10.")).toBeVisible();
});

const EMPTY: [string, Partial<Answer>, string][] = [
  ["nobody said it", { outcome: "no_feedback" }, "No customer talked about this in these days."],
  [
    "it is not our topic",
    { outcome: "not_about_feedback", from_day: null, to_day: null },
    "This page only knows what your customers said.",
  ],
  ["it is not clear", { outcome: "not_understood" }, "Ask again in other words"],
  [
    "all time",
    { outcome: "no_feedback", from_day: null },
    "Everything until 21 December 2026",
  ],
  [
    "zero is a number",
    { outcome: "no_feedback", numbers: { ...numbers, now: { ...numbers.now, matching: 0 } } },
    "0 of 20 customers complained about coffee or filter coffee",
  ],
  [
    "a number without a reason",
    { outcome: "answered", numbers, no_reasons: true },
    "Nobody said more about this",
  ],
  [
    "the AI failed",
    { outcome: "only_sources", sources: ANSWER.sources },
    "The AI could not write an answer that fits.",
  ],
  [
    "no topic with this name",
    { outcome: "answered", could_not_count: true, sources: ANSWER.sources, points: ANSWER.points },
    "There is no exact number for this",
  ],
];
for (const [name, answer, text] of EMPTY) {
  test(`the page is honest: ${name}`, async ({ page }) => {
    await open(page, { ...NOTHING, ...answer });
    await ask(page, "What about the coffee?");
    await expect(turn(page, "What about the coffee?").getByText(text)).toBeVisible();
    await expect(page.getByText(/NaN|Infinity|undefined|null/)).toHaveCount(0);
  });
}

test("a problem keeps the question, and one tap tries again", async ({ page }) => {
  const api = await open(page, "assistant_unavailable", "rate_limited");
  await ask(page, "Why the coffee?");
  await expect(page.getByText("The assistant can't answer right now.")).toBeVisible();
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Wait a minute, then try again.")).toBeVisible();
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Customers said that the coffee was cold.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Why the coffee?" })).toHaveCount(1);
  expect(api.questions.map(({ question }) => question)).toEqual(Array(3).fill("Why the coffee?"));
});

test("while it works, nobody can ask twice", async ({ page }) => {
  const api = await open(page);
  let finish = () => {};
  const wait = new Promise<void>((done) => (finish = done));
  await page.route("**/assistant/ask", async (route) => {
    await wait;
    await route.fallback();
  });
  await ask(page, "Why the coffee?");
  await expect(page.getByText("Looking through the feedback…")).toBeVisible();
  await page.getByLabel("Your question").fill("and the tea?");
  await page.getByLabel("Your question").press("Enter");
  await expect(page.getByRole("button", { name: "Ask", exact: true })).toBeDisabled();
  finish();
  await expect(page.getByText("Customers said that the coffee was cold.")).toBeVisible();
  await expect(page.getByLabel("Your question")).toHaveValue("and the tea?");
  expect(api.questions).toHaveLength(1);
});

test("a new answer is in view, and the box for the next question too", async ({ page }) => {
  await open(page);
  for (const question of ["first one?", "second one?", "third one?"]) {
    await ask(page, question);
    await expect(turn(page, question).getByText("that the coffee was cold")).toBeInViewport();
    await expect(page.getByRole("heading", { name: question })).toBeInViewport();
    await expect(page.getByLabel("Your question")).toBeInViewport();
  }
});

test("the list understands a link with several areas", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  await page.goto("/dashboard/feedback?category=price&category=service&category=nonsense");
  await expect(page.getByLabel("About").locator("option:checked")).toHaveText("Price, Service");
  await expect
    .poll(() => api.asked)
    .toContain("GET /feedback?category=price&category=service");
  await page.getByLabel("About").selectOption("Food");
  await expect(page).toHaveURL("/dashboard/feedback?category=food_quality");
});

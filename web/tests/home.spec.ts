import { expect, test, type Page } from "@playwright/test";
import { FakeDashboard, NUMBERS } from "./fake-dashboard";

async function open(page: Page, numbers = NUMBERS, address = "/dashboard") {
  const api = await FakeDashboard.start(page);
  api.numbers = numbers;
  await page.goto(address);
  await expect(page.getByRole("heading", { name: "Day by day" })).toBeVisible();
  return api;
}

/** The last part of a chart column, drawn for the 21st of December. */
const lastColumn = (page: Page) => page.locator(".recharts-bar").first().locator("path").last();

test("the first page says how it is going", async ({ page }) => {
  await open(page);
  await expect(
    page.getByRole("heading", { name: "6 of 20 customers had a complaint" }),
  ).toBeVisible();
  await expect(
    page.getByText("That is 30%. In the 7 days before, it was 50% (5 of 10)."),
  ).toBeVisible();
  await expect(page.getByText("14 of 20 said something good.")).toBeVisible();
  await expect(page.getByText("not counted")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Home" })).toHaveAttribute("aria-current", "page");
});

test("a click on a number shows the feedback behind it", async ({ page }) => {
  const api = await open(page);
  await page.getByRole("link", { name: /^coffee 3 of 20 1 of 10 in the time before$/ }).click();
  const wanted = "sentiment=negative&aspect=coffee&from_day=2026-12-15&to_day=2026-12-21";
  await expect(page).toHaveURL(`/dashboard/feedback?status=done&${wanted}`);
  await expect.poll(() => api.asked).toContain(`GET /feedback?status=done&${wanted}`);
  await expect(page.getByRole("link", { name: "Home" })).not.toHaveAttribute("aria-current");

  await expect(page.getByText("Only about coffee.")).toBeVisible();
  await page.getByRole("button", { name: "Show all topics" }).click();
  await expect(page.getByText("Only about")).toHaveCount(0);
  await expect(page.getByLabel("Feeling")).toHaveValue("negative"); // the others stay
});

test("another period stays in the address", async ({ page }) => {
  const api = await open(page);
  await expect(page.getByLabel("Last 7 days")).toBeChecked();
  await page.getByText("Last 30 days").click();
  await expect(page).toHaveURL("/dashboard?days=30");
  await expect.poll(() => api.asked).toContain("GET /analytics/summary?days=30");
  await expect.poll(() => api.asked).toContain("GET /analytics/trend?days=30");
  await expect(page.getByText("In the 30 days before")).toHaveCount(2);

  await page.goto("/dashboard?days=5000"); // someone changed the address
  await expect(page.getByLabel("Last 7 days")).toBeChecked();
});

test("the chart shows each day, and for one category too", async ({ page }) => {
  const api = await open(page);
  await expect(page.locator(".recharts-bar").first().locator("path")).toHaveCount(5); // 2 quiet
  await lastColumn(page).hover();
  await expect(page.getByText("21 December")).toBeVisible();
  await expect(page.getByText("With a complaint: 2 of 5")).toBeVisible();

  await page.getByText("Show as a table").click();
  const rows = page.getByRole("row");
  await expect(rows).toHaveCount(8);
  await expect(rows.nth(1)).toHaveText("21 Dec52"); // newest first

  await page.getByLabel("Complaints about").selectOption("Price");
  await expect.poll(() => api.asked).toContain("GET /analytics/trend?days=7&category=price");
  await expect(rows.nth(1)).toHaveText("21 Dec50");
});

test("small and empty numbers are said honestly", async ({ page }) => {
  const nothing = { ...NUMBERS.before, feedbacks: 0, with_complaint: 0, with_praise: 0 };
  await open(page, {
    now: { ...NUMBERS.now, feedbacks: 1, with_complaint: 0, with_praise: 1 },
    before: nothing,
    not_read: 1,
    complaints: [],
    praise: [{ name: "tea", now: 1, before: 0 }],
  });
  await expect(page.getByRole("heading", { name: "0 of 1 customer had" })).toBeVisible();
  await expect(page.getByText("In the 7 days before, there was no feedback.")).toHaveCount(2);
  await expect(page.getByText("1 more is not counted, because nobody could read it")).toBeVisible();
  await expect(page.getByText("No complaints in this time.")).toBeVisible();
});

test("a new restaurant without any feedback", async ({ page }) => {
  const nothing = { ...NUMBERS.now, feedbacks: 0, with_complaint: 0, with_praise: 0 };
  await open(page, { now: nothing, before: nothing, not_read: 0, complaints: [], praise: [] });
  await expect(page.getByText("No feedback in the last 7 days.")).toBeVisible();
  await expect(page.getByText(/NaN|Infinity|undefined/)).toHaveCount(0);
});

test("the page says when the AI has reached its limit", async ({ page }) => {
  await page.clock.install();
  const api = await open(page);
  const note = page.getByText("The AI has reached its limit for today.");
  await expect(note).toHaveCount(0);
  for (const [waiting, words] of [
    [0, "New recordings are safe."],
    [1, "1 recording is safe and waits."],
    [3, "3 recordings are safe and wait."],
  ] as const) {
    api.aiToday = { limit_reached: true, waiting };
    await page.clock.runFor(61_000);
    await expect(note).toBeVisible();
    await expect(page.getByText(words)).toBeVisible();
  }
});

test("the menu of a phone stays in one row on every page", async ({ page, isMobile }) => {
  test.skip(!isMobile, "a tablet has enough room");
  await open(page);
  for (const name of ["Home", "Ask", "Feedback", "Review", "Reports", "Settings"]) {
    const link = page.getByRole("navigation").getByRole("link", { name });
    await link.click();
    await expect(link).toHaveAttribute("aria-current", "page");
    const tops = await page
      .getByRole("navigation")
      .getByRole("link")
      .evaluateAll((links) => links.map((one) => Math.round(one.getBoundingClientRect().top)));
    expect(new Set(tops).size, `the menu on ${name}`).toBe(1);
  }
});

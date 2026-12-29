import { expect, test, type Page } from "@playwright/test";
import type { Schemas } from "../src/lib/api/client";
import { FakeDashboard, REPORT } from "./fake-dashboard";

async function open(page: Page, changes: Partial<Schemas["WeeklyReport"]> = {}) {
  const api = await FakeDashboard.start(page);
  api.reports = [{ ...REPORT, ...changes }];
  await page.goto(`/dashboard/reports/${REPORT.id}`);
  await expect(page.getByRole("heading", { name: "21 to 27 December" })).toBeVisible();
  return api;
}

const headline = (page: Page) =>
  page.getByRole("heading", { name: "12 of 20 customers had a complaint" });

test("from the menu to the report of last week", async ({ page }) => {
  await FakeDashboard.start(page);
  await page.goto("/dashboard");
  await page.getByRole("link", { name: "Reports" }).click();
  await page.getByRole("link", { name: "21 to 27 Dec 12 of 20 had a complaint" }).click();

  await expect(headline(page)).toBeVisible();
  await expect(page.getByText("In the 7 days before, it was 28% (5 of 18).")).toBeVisible();
  await expect(page.getByText("Counted on Monday, 28 December")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Summary, written by AI" })).toBeVisible();
  await expect(page.getByText(REPORT.overall!)).toBeVisible();
  await expect(page.getByText("Customers reported cold or weak coffee.")).toBeVisible();
  await expect(page.getByText("4 of 18 in the week before")).toBeVisible();
  await expect(page.getByRole("link", { name: "Reports", exact: true })).toHaveAttribute(
    "aria-current",
    "page",
  );
});

test("every point leads to the feedback behind it", async ({ page }) => {
  const api = await open(page);
  await page.getByRole("link", { name: "“coffee ठंडी थी” The coffee was cold." }).click();
  await expect(page.getByRole("heading", { name: "What the customer said" })).toBeVisible();

  await page.goBack();
  await page.getByRole("link", { name: "6 of 20 customers" }).click();
  const wanted = "sentiment=negative&aspect=coffee&from_day=2026-12-21&to_day=2026-12-27";
  await expect.poll(() => api.asked).toContain(`GET /feedback?status=done&${wanted}`);
});

test("the numbers are there before the words, which come by themselves", async ({ page }) => {
  await page.clock.install();
  const api = await open(page, {
    words_status: "waiting",
    overall: null,
    complaints: REPORT.complaints.map((topic) => ({ ...topic, sentence: null })),
  });
  await expect(headline(page)).toBeVisible();
  await expect(page.getByText("The summary is not written yet.")).toBeVisible();
  await expect(page.getByText("written by AI")).toHaveCount(0);

  api.reports = [REPORT];
  await page.clock.fastForward(61_000);
  await expect(page.getByText(REPORT.overall!)).toBeVisible();
  await expect(page.getByText("The summary is not written yet.")).toHaveCount(0);
});

test("without a summary, the page says why", async ({ page }) => {
  await open(page, { words_status: "failed", overall: null });
  await expect(page.getByText("The AI could not write a summary that fits")).toBeVisible();
  await expect(headline(page)).toBeVisible();

  const one = { ...REPORT.now, feedbacks: 1, with_complaint: 0, with_praise: 1 };
  await open(page, { words_status: "too_few", overall: null, now: one, complaints: [] });
  await expect(page.getByText("too few for a summary")).toBeVisible();
  await expect(page.getByText("No complaints in this week.")).toBeVisible();
});

test("a week that nobody could read", async ({ page }) => {
  const nothing = { ...REPORT.now, feedbacks: 0, with_complaint: 0, with_praise: 0 };
  const empty = { complaints: [], praise: [], overall: null, words_status: "too_few" as const };
  await open(page, { ...empty, now: nothing, not_read: 2 });
  await expect(page.getByText("2 came in, but nobody could read them.")).toBeVisible();
  await expect(page.getByText(/NaN|Infinity|undefined/)).toHaveCount(0);
  await page.getByRole("link", { name: "All reports" }).click();
  await expect(page.getByText("Nothing could be read")).toBeVisible();
});

test("a new restaurant, a wrong address, and a week over New Year", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  api.reports = [];
  await page.goto("/dashboard/reports");
  await expect(page.getByText("There is no report yet.")).toBeVisible();

  await page.goto("/dashboard/reports/nothing-here");
  await expect(page.getByText("This report does not exist.")).toBeVisible();

  const newYear = { ...REPORT.now, from_day: "2026-12-28", to_day: "2027-01-03" };
  api.reports = [{ ...REPORT, now: newYear }];
  await page.getByRole("link", { name: "All reports" }).click();
  await expect(page.getByRole("link", { name: "28 Dec to 3 Jan" })).toBeVisible();
});

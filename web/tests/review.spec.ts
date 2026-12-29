import { expect, test, type Page } from "@playwright/test";
import { FakeDashboard, unread } from "./fake-dashboard";

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

async function open(page: Page): Promise<FakeDashboard> {
  const api = await FakeDashboard.start(page);
  api.feedback = [unread("first"), unread("second")];
  await page.goto("/dashboard/feedback/first");
  await expect(page.getByRole("heading", { name: "What it means" })).toBeVisible();
  return api;
}

type Text = { feeling: string; about: string; what: string; sentence: string };
const COLD = {
  feeling: "Bad",
  about: "Drinks",
  what: "coffee",
  sentence: "The coffee was cold",
};
const GOOD = {
  feeling: "Good",
  about: "Service",
  what: "service",
  sentence: "The service was good.",
};

async function write(page: Page, { feeling, about, what, sentence }: Text) {
  await page.getByLabel(feeling, { exact: true }).check();
  await page.getByLabel("About").selectOption(about);
  await page.getByLabel("What exactly").fill(what);
  await page.getByLabel("One sentence in English").fill(sentence);
  await button(page, "Keep this point").click();
}

test("a manager finds what needs help, corrects it, and goes on with the next", async ({
  page,
}) => {
  const api = await FakeDashboard.start(page);
  api.feedback = [unread("first"), unread("second")];
  await page.goto("/dashboard");
  await page.getByRole("link", { name: "Review (2)" }).click();
  await page.getByText("Needs your help").first().click();

  await button(page, "Coffee").click();
  await button(page, "थी!").click();
  await write(page, COLD);
  await button(page, "थी,").click(); // the last word first, that works too
  await button(page, "Service").click();
  await write(page, GOOD);
  await expect(page.getByLabel("Summary for the list")).toHaveValue(
    "The coffee was cold. The service was good.",
  );
  await button(page, "Save and finish").click();

  await expect(page).toHaveURL("/dashboard/review");
  await expect(page.getByRole("link", { name: "Review (1)" })).toBeVisible();
  await expect(page.getByText("Needs your help")).toHaveCount(1);
  expect(api.sent).toEqual({
    summary: "The coffee was cold. The service was good.",
    observations: [
      {
        category: "drink_quality",
        sentiment: "negative",
        aspect: "coffee",
        observation: "The coffee was cold",
        evidence: "Coffee ठंडी थी", // without the "!"
      },
      {
        category: "service",
        sentiment: "positive",
        aspect: "service",
        observation: "The service was good.",
        evidence: "Service अच्छी थी",
      },
    ],
  });
});

test("a quote is chosen with two taps, and a third tap starts again", async ({ page }) => {
  await open(page);
  await expect(button(page, "😀")).toHaveCount(0); // no word, so nothing to tap
  await button(page, "but").click();
  await expect(page.getByText("“but”")).toBeVisible();
  await button(page, "ठंडी").click();
  await expect(page.getByText("“but Coffee ठंडी”")).toBeVisible();
  await expect(button(page, "Coffee")).toHaveAttribute("aria-pressed", "true");
  await page.getByLabel("What exactly").fill("coffee");
  await button(page, "Service").click();
  await expect(page.getByText("“Service”")).toBeVisible();
  await expect(page.getByLabel("What exactly")).toHaveValue("coffee"); // what is typed stays
});

test("a point can be changed, kept as it was, and removed", async ({ page }) => {
  await open(page);
  await button(page, "Coffee").click();
  await write(page, COLD);
  await button(page, "Change coffee").click();
  await expect(page.getByLabel("Bad", { exact: true })).toBeChecked();
  await page.getByLabel("What exactly").fill("cold coffee");
  await button(page, "Cancel").click();
  await expect(page.getByText("Bad: coffee")).toBeVisible();

  await button(page, "Change coffee").click();
  await page.getByLabel("What exactly").fill("cold coffee");
  await button(page, "Keep this point").click();
  await expect(page.getByText("Bad: cold coffee")).toBeVisible();
  await expect(page.getByText("Bad: coffee")).toHaveCount(0);

  await button(page, "Remove cold coffee").click();
  await expect(button(page, "Finish without points")).toBeVisible();
});

test("a point that is not ready can't be forgotten", async ({ page }) => {
  await open(page);
  await button(page, "Coffee").click();
  await write(page, COLD);
  await button(page, "Service").click();
  await expect(button(page, "Save and finish")).toHaveCount(0);
  await button(page, "Cancel").click();
  await expect(button(page, "Save and finish")).toBeVisible();
});

test("everything must be filled in, and in English", async ({ page }) => {
  const api = await open(page);
  await button(page, "Coffee").click();
  await write(page, { ...COLD, sentence: "Coffee ठंडी थी" });
  await expect(page.getByText("in English letters.")).toBeVisible();
  await write(page, { ...COLD, what: "   " });
  await expect(page.getByText("Fill in every field.")).toBeVisible();
  await write(page, { ...COLD, what: "crème brûlée" });
  await expect(page.getByText("Bad: crème brûlée")).toBeVisible();

  await page.getByLabel("Summary for the list").fill("कॉफ़ी");
  await button(page, "Save and finish").click();
  await expect(page.getByText("in English letters.")).toBeVisible();
  expect(api.sent).toBeNull();
});

test("the customer said nothing about the restaurant", async ({ page }) => {
  const api = await open(page);
  await button(page, "Finish without points").click();
  await button(page, "Back").click();
  await button(page, "Finish without points").click();
  await button(page, "Yes, nothing about us").click();
  await expect(page).toHaveURL("/dashboard/review");
  expect(api.sent).toEqual({ summary: "", observations: [] });
});

test("two managers with the same feedback", async ({ page }) => {
  const api = await open(page);
  await button(page, "Coffee").click();
  await write(page, COLD);
  api.feedback[0].status = "done"; // the other one was faster
  await button(page, "Save and finish").click();
  await expect(page.getByText("Someone else has already finished this one.")).toBeVisible();
});

test("the work is not lost when saving fails", async ({ page }) => {
  await open(page);
  await button(page, "Coffee").click();
  await write(page, COLD);
  await page.route("**/review", (route) => route.abort());
  await button(page, "Save and finish").click();
  await expect(page.getByText("No connection.")).toBeVisible();
  await expect(page.getByText("Bad: coffee")).toBeVisible();

  await page.unroute("**/review");
  await button(page, "Save and finish").click();
  await expect(page).toHaveURL("/dashboard/review");
});

test("nothing to do", async ({ page }) => {
  await FakeDashboard.start(page);
  await page.goto("/dashboard/review");
  await expect(page.getByText("Nothing needs your help right now.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Review", exact: true })).toBeVisible();
});

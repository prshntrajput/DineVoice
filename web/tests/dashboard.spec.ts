import { expect, test } from "@playwright/test";
import { COFFEE, FakeDashboard } from "./fake-dashboard";

const DETAIL = `/dashboard/feedback/${COFFEE.id}`;

test("an owner logs in, sees the feedback and logs out", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  api.loggedIn = false;
  await page.goto("/");
  await expect(page).toHaveURL("/login");

  await page.getByLabel("Email").fill("owner@example.com");
  await page.getByLabel("Password").fill("wrong");
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByText("Email or password is wrong.")).toBeVisible();

  await page.getByLabel("Password").fill("right password");
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page).toHaveURL("/dashboard");
  await expect(page.getByText("Test Cafe")).toBeVisible();

  await page.getByRole("link", { name: "Feedback", exact: true }).click();
  await page.getByText("Good service, but cold coffee.").click();
  await expect(page).toHaveURL(DETAIL);
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page).toHaveURL("/login");
  await page.goBack(); // the next person at this computer tries to look
  await expect(page).toHaveURL("/login");
  await expect(page.getByText("Good service, but cold coffee.")).toHaveCount(0);
});

test("a logout that did not work is not hidden", async ({ page }) => {
  await FakeDashboard.start(page);
  await page.route("**/auth/logout", (route) => route.abort());
  await page.goto("/dashboard/feedback");
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page.getByText("You are still logged in.")).toBeVisible();
  await expect(page).toHaveURL("/dashboard/feedback");
});

test("the list shows days as people in the restaurant count them", async ({ page }) => {
  await FakeDashboard.start(page);
  await page.goto("/dashboard/feedback");
  await expect(page.getByRole("heading", { name: "21 December" })).toBeVisible();
  await expect(page.getByText("12:30 am")).toBeVisible();
  await expect(page.getByText("Bad: coffee")).toBeVisible();
  await expect(page.getByText("Good: service")).toBeVisible();
});

test("new feedback appears without a reload", async ({ page }) => {
  await page.clock.install();
  const api = await FakeDashboard.start(page);
  api.feedback = [];
  await page.goto("/dashboard/feedback");
  await expect(page.getByText("No feedback yet.")).toBeVisible();
  api.feedback = [COFFEE];
  await page.clock.runFor(16_000);
  await expect(page.getByText("Good service, but cold coffee.")).toBeVisible();
});

test("older feedback comes page by page", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  api.feedback = [1, 2, 3, 4, 5].map((n) => ({ ...COFFEE, id: `${n}`, summary: `Number ${n}` }));
  await page.goto("/dashboard/feedback");
  const older = page.getByRole("button", { name: "Show older feedback" });
  await older.click();
  await expect(page.getByText("Number 4")).toBeVisible();
  await older.click();
  await expect(page.getByText(/^Number/)).toHaveText([1, 2, 3, 4, 5].map((n) => `Number ${n}`));
  await expect(older).toHaveCount(0);
});

test("filters go to our API and stay in the address", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  await page.goto("/dashboard/feedback");
  await page.getByLabel("Feeling").selectOption("Bad");
  await page.getByLabel("About").selectOption("Waiting time");
  await page.getByLabel("From").fill("2026-12-01");
  await expect(page).toHaveURL(
    "/dashboard/feedback?sentiment=negative&category=waiting_time&from_day=2026-12-01",
  );
  await expect
    .poll(() => api.asked)
    .toContain("GET /feedback?category=waiting_time&sentiment=negative&from_day=2026-12-01");

  await page.getByLabel("Status").selectOption("Needs your help");
  await page.getByRole("button", { name: "Show all feedback" }).click();
  await expect(page.getByText("Good service, but cold coffee.")).toBeVisible();

  // Someone changed the address. "toString" is special: every object in JavaScript has it.
  await page.goto("/dashboard/feedback?status=toString&sentiment=nonsense");
  await expect(page.getByText("Good service, but cold coffee.")).toBeVisible();
  expect(api.asked).toContain("GET /feedback");
  expect(api.asked.join()).not.toMatch(/toString|nonsense/);
});

test("two quick choices are both kept", async ({ page }) => {
  await FakeDashboard.start(page);
  await page.goto("/dashboard/feedback");
  await expect(page.getByText("Good service, but cold coffee.")).toBeVisible();
  await page.evaluate(() => {
    // Both in the same moment, before the page can show the first one.
    for (const [place, value] of ["negative", "waiting_time"].entries()) {
      const select = document.querySelectorAll("select")[place];
      select.value = value;
      select.dispatchEvent(new Event("change", { bubbles: true }));
    }
  });
  await expect(page.getByLabel("Feeling")).toHaveValue("negative");
  await expect(page.getByLabel("About")).toHaveValue("waiting_time");
});

test("every point shows its proof in the customer's words", async ({ page }) => {
  await FakeDashboard.start(page);
  await page.goto("/dashboard/feedback");
  await page.getByText("Good service, but cold coffee.").click();
  await expect(page).toHaveURL(DETAIL);

  const marks = page.locator("mark");
  await expect(marks).toHaveText(["Service अच्छी थी", "Coffee ठंडी थी"]);
  await expect(page.getByText("found by AI")).toBeVisible();
  await expect(page.getByText("fixed by a manager")).toBeVisible();

  const coffee = page.getByRole("button", { name: "The coffee was cold." });
  await coffee.click();
  await expect(marks.nth(1)).toHaveAttribute("data-chosen", "true");
  await expect(marks.nth(0)).toHaveAttribute("data-chosen", "false");
  await marks.nth(0).click(); // and the other way round
  await expect(coffee).toHaveAttribute("aria-pressed", "false");
});

test("quotes can overlap", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  const [first, second] = COFFEE.points;
  api.feedback = [
    {
      ...COFFEE,
      transcript: "one two three four",
      points: [
        { ...first, place: [0, 13] },
        { ...second, place: [4, 18] },
      ],
    },
  ];
  await page.goto(DETAIL);
  await expect(page.locator("mark")).toHaveText(["one ", "two three", " four"]);
  await page.getByRole("button", { name: second.observation }).click();
  await expect(page.locator("mark[data-chosen=true]")).toHaveText(["two three", " four"]);
});

test("the text of a customer or the AI is never run as code", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  const evil = "<img src=x onerror=\"document.title='hacked'\">";
  api.feedback = [{ ...COFFEE, summary: evil, transcript: evil, points: [] }];
  await page.goto("/dashboard/feedback");
  await expect(page.getByText(evil)).toBeVisible();
  await page.goto(DETAIL);
  await expect(page.getByText(evil)).toBeVisible();
  await expect(page).not.toHaveTitle("hacked");
});

test("a missing recording is not asked for again and again", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  await page.route("**/made-up-recording", (route) => route.fulfill({ status: 404 }));
  await page.goto(DETAIL);
  await page.getByRole("button", { name: "Listen (12 seconds)" }).click();
  await expect(page.getByText("This recording can't be played.")).toBeVisible();
  expect(api.asked.filter((call) => call.endsWith("/audio")).length).toBe(1);
});

test("a feedback that does not exist", async ({ page }) => {
  await FakeDashboard.start(page);
  await page.goto("/dashboard/feedback/other");
  await expect(page.getByText("This feedback does not exist.")).toBeVisible();
});

test("when the login ends, the next answer leads to the login page", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  await page.goto("/dashboard/feedback");
  await expect(page.getByText("Good service, but cold coffee.")).toBeVisible();
  api.loggedIn = false;
  await page.getByText("Good service, but cold coffee.").click();
  await expect(page).toHaveURL("/login");
});

test("a failed recording can be tried again", async ({ page }) => {
  await page.clock.install();
  const api = await FakeDashboard.start(page);
  const failed = { ...COFFEE, status: "failed" as const, transcript: "", summary: null, points: [] };
  api.feedback = [failed];
  await page.goto(DETAIL);
  await expect(page.getByText("Could not be read")).toBeVisible();
  await expect(page.getByText("Nothing yet.")).toBeVisible();
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Waiting", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);

  api.feedback = [COFFEE]; // the AI has read it now
  await page.clock.runFor(4_000);
  await expect(page.getByText("The coffee was cold.")).toBeVisible();
});

test("the AI can try again as long as there is a recording or a text", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  const failed = { ...COFFEE, status: "failed" as const, has_audio: false, points: [] };
  api.feedback = [failed];
  await page.goto(DETAIL);
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();

  api.feedback = [{ ...failed, transcript: "" }];
  await page.reload();
  await expect(page.getByText("Could not be read")).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
});

test("someone else was faster with the second try", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  api.feedback = [{ ...COFFEE, status: "failed", points: [] }];
  await page.goto(DETAIL);
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
  api.feedback = [COFFEE];
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("The coffee was cold.")).toBeVisible();
});

test("the owner deletes a feedback only after a second yes", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  await page.goto("/dashboard/feedback");
  await page.getByText("Good service, but cold coffee.").click(); // now the list is in the memory
  await page.getByRole("button", { name: "Delete this feedback" }).click();
  await expect(page.getByRole("button", { name: "Keep" })).toBeFocused();
  await page.getByRole("button", { name: "Keep" }).click();
  expect(api.feedback.length).toBe(1);

  await page.getByRole("button", { name: "Delete this feedback" }).click();
  await page.getByRole("button", { name: "Yes, delete it" }).click();
  await expect(page).toHaveURL("/dashboard/feedback");
  await expect(page.getByRole("heading", { name: "Feedback" })).toBeVisible();
  await expect(page.getByText("Good service, but cold coffee.")).toHaveCount(0);
  expect(api.asked).toContain(`DELETE /feedback/${COFFEE.id}`);
  expect(api.asked.filter((call) => call === `GET /feedback/${COFFEE.id}`).length).toBe(1);
});

test("when deleting does not work, the feedback is still here", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  api.storageWorks = false;
  await page.goto(DETAIL);
  await page.getByRole("button", { name: "Delete this feedback" }).click();
  await page.getByRole("button", { name: "Yes, delete it" }).click();
  await expect(page.getByText("That did not work. Try again in a moment.")).toBeVisible();
  await expect(page.getByText("The coffee was cold.")).toBeVisible();
});

test("a manager can not delete a feedback", async ({ page }) => {
  const api = await FakeDashboard.start(page);
  api.role = "manager";
  await page.goto(DETAIL);
  await expect(page.getByText("The coffee was cold.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Delete this feedback" })).toHaveCount(0);
});

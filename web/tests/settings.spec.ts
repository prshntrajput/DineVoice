import { expect, test, type Page } from "@playwright/test";
import { COST, FakeDashboard } from "./fake-dashboard";

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

async function open(page: Page, change?: (api: FakeDashboard) => void): Promise<FakeDashboard> {
  const api = await FakeDashboard.start(page);
  change?.(api);
  await page.goto("/dashboard/settings");
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  return api;
}

test("an owner adds a tablet and sees when it is connected", async ({ page }) => {
  await page.clock.install();
  const api = await open(page);
  await page.getByLabel("Name of the new tablet").fill("Table 4");
  await button(page, "Add tablet").click();
  await expect(page.getByText("5HXM-QNPV")).toBeVisible();
  await expect(page.getByText(/^localhost:\d+\/pair$/)).toBeVisible();
  await expect(page.getByText("Waiting for its code")).toBeVisible();
  await expect(page.getByLabel("Name of the new tablet")).toHaveValue("");

  api.tablets[1].status = "paired"; // someone typed the code on the tablet
  await page.clock.runFor(5_000);
  await expect(page.getByText("Table 4 is connected.")).toBeVisible();
  await expect(page.getByText("5HXM-QNPV")).toHaveCount(0);
});

test("a tablet is removed only after a second yes", async ({ page }) => {
  const api = await open(page);
  await button(page, "Remove Table 1").click();
  await button(page, "Keep").click();
  expect(api.tablets.length).toBe(1);
  await button(page, "Remove Table 1").click();
  await button(page, "Yes, remove Table 1").click();
  await expect(page.getByText("No tablets yet.")).toBeVisible();
  expect(api.tablets.length).toBe(0);
});

test("an old code says what to do", async ({ page }) => {
  await open(page, (api) => (api.tablets[0].status = "code_expired"));
  await expect(page.getByText("Remove this tablet and add it again.")).toBeVisible();
});

test("an owner adds and removes a manager", async ({ page }) => {
  const api = await open(page);
  await page.getByLabel("Email of the new manager").fill("asha@example.com");
  await page.getByLabel("First password").fill("too short");
  await button(page, "Add manager").click();
  expect(api.asked).not.toContain("POST /managers"); // the browser shows what is missing

  await page.getByLabel("First password").fill("long enough");
  await button(page, "Add manager").click();
  await expect(page.getByText("This email already has an account.")).toBeVisible();

  await page.getByLabel("Email of the new manager").fill("ravi@example.com");
  await button(page, "Add manager").click();
  await expect(page.getByText("ravi@example.com")).toBeVisible();
  expect(api.sent).toEqual({ email: "ravi@example.com", password: "long enough" });
  await expect(page.getByLabel("First password")).toHaveValue("");

  await button(page, "Remove ravi@example.com").click();
  await button(page, "Yes, remove ravi@example.com").click();
  await expect(page.getByText("ravi@example.com")).toHaveCount(0);
  await expect(page.getByText("asha@example.com")).toBeVisible();
});

test("a manager sees only what a manager may change", async ({ page }) => {
  const api = await open(page, (api) => (api.role = "manager"));
  await expect(page.getByRole("heading", { name: "Menu words" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Your password" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Tablets" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Managers" })).toHaveCount(0);
  expect(api.asked).not.toContain("GET /devices");
});

test("menu words are written one on each line", async ({ page }) => {
  const api = await open(page);
  const box = page.getByLabel("One word or dish on each line");
  await expect(box).toHaveValue("ghee\nkadhi");
  await box.fill("ghee\n\n  कढ़ी चावल , paneer tikka\n");
  await expect(page.getByText("3 of 50")).toBeVisible();
  await button(page, "Save menu words").click();
  await expect(page.getByText("Saved.")).toBeVisible();
  expect(api.menuWords).toEqual(["ghee", "कढ़ी चावल", "paneer tikka"]);
  await expect(box).toHaveValue("ghee\nकढ़ी चावल\npaneer tikka");
  await box.fill("dal");
  await expect(page.getByText("Saved.")).toHaveCount(0);
});

test("too many menu words are not sent", async ({ page }) => {
  const api = await open(page);
  const box = page.getByLabel("One word or dish on each line");
  await box.fill(Array.from({ length: 51 }, (_, n) => `dish ${n}`).join("\n"));
  await button(page, "Save menu words").click();
  await expect(page.getByText("Only 50 fit.")).toBeVisible();
  await box.fill("x".repeat(51));
  await button(page, "Save menu words").click();
  await expect(page.getByText("is too long.")).toBeVisible();
  expect(api.asked).not.toContain("PUT /restaurant/menu-words");
});

test("typed menu words are not lost when saving fails", async ({ page }) => {
  await open(page);
  await page.route("**/menu-words", (route) => route.abort());
  const box = page.getByLabel("One word or dish on each line");
  await box.fill("biryani");
  await button(page, "Save menu words").click();
  await expect(page.getByText("No connection.")).toBeVisible();
  await expect(box).toHaveValue("biryani");
});

test("changing the own password", async ({ page }) => {
  const api = await open(page);
  await page.getByLabel("Old password").fill("wrong");
  await page.getByLabel("New password").fill("a new long one");
  await button(page, "Change password").click();
  await expect(page.getByText("The old password is wrong.")).toBeVisible();
  await expect(page).toHaveURL("/dashboard/settings");

  await page.getByLabel("Old password").fill("right password");
  await button(page, "Change password").click();
  await expect(page.getByText("is logged out.")).toBeVisible();
  expect(api.sent).toEqual({ old_password: "right password", new_password: "a new long one" });
  await expect(page.getByLabel("New password")).toHaveValue("");
});

test("saving after the login has ended leads to the login page", async ({ page }) => {
  const api = await open(page);
  api.loggedIn = false;
  await button(page, "Save menu words").click();
  await expect(page).toHaveURL("/login");
});

test("an owner sees what the AI costs", async ({ page }) => {
  await open(page);
  await expect(page.getByText("₹12.40 today. The limit is ₹200.00 a day.")).toBeVisible();
  await expect(page.getByText("₹1,310.50 this month, for 240 recordings.")).toBeVisible();
  const table = page.getByRole("table", { name: "This month, for each kind of work" });
  await expect(table.getByRole("row")).toHaveText([
    "WorkTimesCost",
    "Turning voices into text3 did not work243₹1,200.00",
    "Finding the points in a text251₹110.40",
    "Writing answers2₹0.10",
    "Searching for your questions2under ₹0.01",
  ]);
});

test("a new month has no table yet", async ({ page }) => {
  await open(page, (api) => {
    api.cost = { ...COST, rupees_today: 0, rupees: 0, feedbacks: 0, steps: [] };
  });
  await expect(page.getByText("₹0.00 this month, for 0 recordings.")).toBeVisible();
  await expect(page.getByRole("table")).toHaveCount(0);
});

test("a manager does not see money", async ({ page }) => {
  const api = await open(page, (api) => (api.role = "manager"));
  await expect(page.getByRole("heading", { name: "Your password" })).toBeVisible();
  await expect(page.getByText("Cost of the AI")).toHaveCount(0);
  expect(api.asked).not.toContain("GET /usage");
});

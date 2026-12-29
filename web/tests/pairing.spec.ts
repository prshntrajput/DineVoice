import { expect, test } from "@playwright/test";
import { FakeApi } from "./fake-api";

test("a new tablet asks for its code and then shows the first screen", async ({ page }) => {
  const api = await FakeApi.start(page);
  api.mode = "not_paired";
  await page.goto("/record");
  await page.getByRole("link", { name: "Type the code" }).click();

  api.mode = "ok";
  await page.getByLabel("Code").fill("wrng-2345");
  await page.getByRole("button", { name: "Connect tablet" }).click();
  await expect(page.getByText("This code is wrong or too old.")).toBeVisible();

  await page.getByLabel("Code").fill("abcd-2345");
  await page.getByRole("button", { name: "Connect tablet" }).click();
  await expect(page.getByRole("heading", { name: "How was your food today?" })).toBeVisible();
});

const PROBLEMS = [
  { mode: "offline", title: "No connection" },
  { mode: "broken", title: "Our server does not answer" }, // then nobody should check the Wi-Fi
] as const;

for (const { mode, title } of PROBLEMS) {
  test(`a new tablet says what is wrong: ${mode}`, async ({ page }) => {
    const api = await FakeApi.start(page);
    api.mode = mode;
    await page.goto("/record");
    await expect(page.getByRole("heading", { name: title })).toBeVisible();
    api.mode = "ok";
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(page.getByRole("heading", { name: "How was your food today?" })).toBeVisible();
  });
}

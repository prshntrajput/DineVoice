import { expect, test } from "@playwright/test";
import { FakeApi } from "./fake-api";

test("a new tablet asks for its code and then shows the first screen", async ({ page }) => {
  const api = await FakeApi.start(page);
  api.mode = "not_paired";
  await page.goto("/");
  await page.getByRole("link", { name: "Type the code" }).click();

  api.mode = "ok";
  await page.getByLabel("Code").fill("wrng-2345");
  await page.getByRole("button", { name: "Connect tablet" }).click();
  await expect(page.getByText("This code is wrong or too old.")).toBeVisible();

  await page.getByLabel("Code").fill("abcd-2345");
  await page.getByRole("button", { name: "Connect tablet" }).click();
  await expect(page.getByRole("heading", { name: "How was your food today?" })).toBeVisible();
});

test("a new tablet without internet says so", async ({ page }) => {
  const api = await FakeApi.start(page);
  api.mode = "offline";
  await page.goto("/record");
  await expect(page.getByRole("heading", { name: "No connection" })).toBeVisible();
  api.mode = "ok";
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { name: "How was your food today?" })).toBeVisible();
});

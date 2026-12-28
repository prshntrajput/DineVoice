import { expect, test, type Page } from "@playwright/test";
import { FakeApi, TABLET } from "./fake-api";

const plate = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const button = (page: Page, name: string) => page.getByRole("button", { name });
const headline = (page: Page, text: string) => page.getByRole("heading", { name: text });

async function open(page: Page): Promise<FakeApi> {
  const api = await FakeApi.start(page);
  await page.goto("/record");
  await expect(headline(page, "How was your food today?")).toBeVisible();
  return api;
}

async function startSpeaking(page: Page) {
  await plate(page, "Tap and speak").click();
  await button(page, "I agree, start").click();
  await expect(headline(page, "Speak, we are listening")).toBeVisible();
}

async function speak(page: Page) {
  await startSpeaking(page);
  await expect(page.getByRole("timer")).toHaveText("1:58");
  await plate(page, "Stop recording").click();
  await expect(headline(page, "Listen before you send")).toBeVisible();
}

async function waiting(page: Page): Promise<number> {
  return page.evaluate(
    () =>
      new Promise<number>((resolve) => {
        const open = indexedDB.open("dinevoice", 1);
        open.onsuccess = () => {
          const count = open.result.transaction("recordings").objectStore("recordings").count();
          count.onsuccess = () => {
            open.result.close();
            resolve(count.result);
          };
        };
      }),
  );
}

test("a customer speaks, listens and sends", async ({ page }) => {
  const api = await open(page);
  await expect(page.getByText("Test Cafe")).toBeVisible();
  await speak(page);

  await plate(page, "Play").click();
  await expect(plate(page, "Pause")).toBeVisible();
  await expect(plate(page, "Play")).toBeVisible(); // it ended by itself

  await button(page, "Send").click();
  await expect(headline(page, "Thank you!")).toBeVisible();
  await expect.poll(() => api.uploads.length).toBe(1);
  expect(api.uploads[0].id).toMatch(/^[0-9a-f-]{36}$/);
  expect(api.uploads[0].consent).toBe("v1");
  expect(api.uploads[0].audioBytes).toBeGreaterThan(2000);
  await expect.poll(() => waiting(page)).toBe(0);

  await expect(headline(page, "How was your food today?")).toBeVisible({ timeout: 8000 });
});

test("without internet it is sent later, one time and with the same ID", async ({ page }) => {
  const api = await open(page);
  await speak(page);
  api.mode = "offline";
  await button(page, "Send").click();
  await expect(headline(page, "Thank you!")).toBeVisible(); // the customer does not have to wait
  await expect.poll(() => api.tries).toBe(1);
  expect(await waiting(page)).toBe(1);

  await page.reload(); // still there after a restart, and the screen works without our API
  await expect(headline(page, "How was your food today?")).toBeVisible();
  expect(await waiting(page)).toBe(1);

  api.mode = "ok";
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await expect.poll(() => waiting(page)).toBe(0);
  expect(api.uploads.length).toBe(1);
});

test("when only our server is down, it tries again by itself", async ({ page }) => {
  await page.clock.install();
  const api = await open(page);
  await startSpeaking(page);
  await page.clock.runFor(3000);
  await plate(page, "Stop recording").click();
  api.mode = "broken";
  await button(page, "Send").click();
  await expect.poll(() => api.tries).toBe(1);
  expect(await waiting(page)).toBe(1);

  api.mode = "ok";
  await page.clock.runFor(31_000);
  await expect.poll(() => waiting(page)).toBe(0);
  expect(api.uploads.length).toBe(1);
});

test("a file that our API refuses does not block the next ones", async ({ page }) => {
  const api = await open(page);
  await speak(page);
  api.mode = "refuses";
  await button(page, "Send").click();
  await expect.poll(() => api.uploads.length).toBe(1);
  await expect.poll(() => waiting(page)).toBe(0);
});

test("a recording never goes to another restaurant", async ({ page }) => {
  const api = await open(page);
  await speak(page);
  api.mode = "offline";
  await button(page, "Send").click();
  await expect.poll(() => api.tries).toBe(1);

  api.mode = "ok";
  api.tablet = { ...TABLET, restaurant_id: "22222222-2222-2222-2222-222222222222" };
  await page.reload();
  await expect.poll(() => waiting(page)).toBe(0);
  expect(api.uploads).toEqual([]);
});

test("the recording stops by itself after 2 minutes", async ({ page }) => {
  await page.clock.install();
  await open(page);
  await startSpeaking(page);
  await page.clock.runFor(121_000);
  await expect(headline(page, "Listen before you send")).toBeVisible();
});

test("if the customer walks away, the next one can't hear the voice", async ({ page }) => {
  await page.clock.install();
  const api = await open(page);
  await startSpeaking(page);
  await page.clock.runFor(3000);
  await plate(page, "Stop recording").click();
  await expect(headline(page, "Listen before you send")).toBeVisible();

  await page.clock.runFor(50_000);
  await plate(page, "Play").click(); // still here
  await page.clock.runFor(50_000);
  await expect(headline(page, "Listen before you send")).toBeVisible();

  await page.clock.runFor(11_000);
  await expect(headline(page, "How was your food today?")).toBeVisible();
  await expect(page.locator("audio")).toHaveCount(0);
  expect(api.uploads).toEqual([]);
});

test("record again throws the first one away", async ({ page }) => {
  const api = await open(page);
  await speak(page);
  await button(page, "Record again").click();
  await expect(page.getByRole("timer")).toHaveText("1:58");
  await plate(page, "Stop recording").click();
  await button(page, "Send").click();
  await expect.poll(() => api.uploads.length).toBe(1);
});

test("a tap by mistake is not a recording", async ({ page }) => {
  await open(page);
  await startSpeaking(page);
  await plate(page, "Stop recording").click();
  await expect(headline(page, "That was too short")).toBeVisible();
});

test("nothing is recorded without a yes", async ({ page }) => {
  await open(page);
  await plate(page, "Tap and speak").click();
  await expect(page.getByText("The recording is deleted after 30 days.")).toBeVisible();
  await button(page, "No, thanks").click();
  await expect(headline(page, "How was your food today?")).toBeVisible();
});

test("a blocked microphone gets a clear answer", async ({ page }) => {
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = () =>
      Promise.reject(new DOMException("no", "NotAllowedError"));
  });
  await open(page);
  await plate(page, "Tap and speak").click();
  await button(page, "I agree, start").click();
  await expect(headline(page, "The microphone is blocked")).toBeVisible();
});

test("a yes that comes too late starts nothing", async ({ page }) => {
  await page.addInitScript(() => {
    const real = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia = async (wish) => {
      await new Promise((resolve) => window.addEventListener("late-yes", resolve, { once: true }));
      const stream = await real(wish);
      Object.assign(window, { stream });
      return stream;
    };
  });
  await open(page);
  await plate(page, "Tap and speak").click();
  await button(page, "I agree, start").click();
  await expect(button(page, "Opening the microphone")).toBeDisabled();
  await button(page, "No, thanks").click();
  await page.evaluate(() => window.dispatchEvent(new Event("late-yes")));
  await page.waitForFunction(() => {
    const { stream } = window as unknown as { stream?: MediaStream };
    return stream?.getTracks().every((track) => track.readyState === "ended");
  });
  await expect(headline(page, "How was your food today?")).toBeVisible();
});

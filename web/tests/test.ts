import { expect, test as base, type Page } from "@playwright/test";

/** Every test also fails if the browser had to block something because of src/proxy.ts. */
export const test = base.extend<{ nothingBlocked: void }>({
  nothingBlocked: [
    async ({ page }, use) => {
      const blocked = await listenForBlocked(page);
      await use();
      expect(blocked, "blocked by the Content-Security-Policy").toEqual([]);
    },
    { auto: true },
  ],
});

/** The browser tells the page about each thing that it blocks, and the page tells us. */
export async function listenForBlocked(page: Page): Promise<string[]> {
  const blocked: string[] = [];
  await page.exposeFunction("tellTest", (what: string) => blocked.push(what));
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (event) => {
      const { tellTest } = window as unknown as { tellTest: (what: string) => void };
      tellTest(`${event.effectiveDirective}: ${event.blockedURI}`);
    });
  });
  return blocked;
}

export { expect, type Page };

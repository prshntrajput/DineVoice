import type { Page, Route } from "@playwright/test";
import type { Schemas } from "../src/lib/api/client";

export const TABLET: Schemas["ThisTablet"] = {
  name: "Table 1",
  restaurant: "Test Cafe",
  restaurant_id: "11111111-1111-1111-1111-111111111111",
};

export type Upload = { id: string; consent: string; audioBytes: number };
type Mode = "ok" | "offline" | "not_paired" | "broken" | "refuses";

function fieldOf(form: string, name: string): string {
  return new RegExp(`name="${name}"\\r\\n\\r\\n(.*?)\\r\\n`).exec(form)?.[1] ?? "";
}

/** Our API, made up. A test can switch it off and on, and look at what arrived. */
export class FakeApi {
  mode: Mode = "ok";
  tablet = TABLET;
  uploads: Upload[] = [];
  /** Every try to send a recording, also the ones that found no internet. */
  tries = 0;

  static async start(page: Page): Promise<FakeApi> {
    const api = new FakeApi();
    await page.route("**/api/v1/**", (route) => api.answer(route));
    return api;
  }

  private async answer(route: Route): Promise<void> {
    if (route.request().url().endsWith("/feedback")) this.tries += 1;
    if (this.mode === "offline") return route.abort("internetdisconnected");
    if (this.mode === "broken") return route.fulfill({ status: 502, body: "<html>Bad gateway" });
    if (this.mode === "not_paired") return this.refuse(route, 401, "not_paired");

    const url = route.request().url();
    if (url.endsWith("/devices/me")) return route.fulfill({ json: this.tablet });
    if (url.endsWith("/devices/pair")) {
      const { code } = route.request().postDataJSON() as Schemas["PairInput"];
      if (code !== "ABCD-2345") return this.refuse(route, 422, "wrong_code");
      return route.fulfill({ json: this.tablet });
    }
    const form = route.request().postDataBuffer()?.toString("latin1") ?? "";
    const id = fieldOf(form, "client_submission_id");
    this.uploads.push({ id, consent: fieldOf(form, "consent_version"), audioBytes: form.length });
    if (this.mode === "refuses") return this.refuse(route, 415, "not_audio");
    return route.fulfill({ status: 202, json: { feedback_id: id, status: "queued" } });
  }

  private refuse(route: Route, status: number, code: string): Promise<void> {
    return route.fulfill({ status, json: { error: { code, message: "", request_id: "" } } });
  }
}

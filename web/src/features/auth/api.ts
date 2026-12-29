import { callApi, sendJson, type Schemas } from "@/lib/api/client";

export type Me = Schemas["Me"];

export function getMe(): Promise<Me> {
  return callApi<Me>("/auth/me");
}

export function logIn(email: string, password: string): Promise<Me> {
  return callApi<Me>("/auth/login", sendJson({ email, password }));
}

export function logOut(): Promise<void> {
  return callApi<void>("/auth/logout", { method: "POST" });
}

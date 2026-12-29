import { callApi, sendJson, type Schemas } from "@/lib/api/client";

export type Tablet = Schemas["Tablet"];
export type PairCode = Schemas["PairCode"];
export type Manager = Schemas["Manager"];

export const getTablets = () => callApi<Tablet[]>("/devices");
export const addTablet = (name: string) => callApi<PairCode>("/devices", sendJson({ name }));
export const removeTablet = (id: string) => callApi<void>(`/devices/${id}`, { method: "DELETE" });

export const getManagers = () => callApi<Manager[]>("/managers");
export const addManager = (person: Schemas["NewManager"]) =>
  callApi<Manager>("/managers", sendJson(person));
export const removeManager = (id: string) => callApi<void>(`/managers/${id}`, { method: "DELETE" });

export const saveMenuWords = (words: string[]) =>
  callApi<void>("/restaurant/menu-words", { ...sendJson({ words }), method: "PUT" });

export const changePassword = (passwords: Schemas["PasswordChange"]) =>
  callApi<void>("/auth/password", sendJson(passwords));

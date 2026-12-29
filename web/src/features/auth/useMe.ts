"use client";

import { useQuery } from "@tanstack/react-query";
import { getMe } from "./api";

/** Who is logged in. Every page can ask, and only the first one really calls our API. */
export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: getMe });
}

import { useQuery } from "@tanstack/react-query";
import { callApi, type Schemas } from "@/lib/api/client";

export type AiCost = Schemas["AiCost"];
export type Step = Schemas["StepCost"]["step"];

const LOOK_AGAIN_MS = 60_000;

/** Every manager may know this one. It has no money in it. */
export function useAiToday() {
  return useQuery({
    queryKey: ["usage", "today"],
    queryFn: () => callApi<Schemas["AiToday"]>("/usage/today"),
    refetchInterval: LOOK_AGAIN_MS,
  });
}

/** Only for the owner. */
export function useAiCost() {
  return useQuery({ queryKey: ["usage"], queryFn: () => callApi<AiCost>("/usage") });
}

"use client";

import { useQuery } from "@tanstack/react-query";
import { callApi, type Schemas } from "@/lib/api/client";

export type Restaurant = Schemas["RestaurantSettings"];

export function useRestaurant() {
  return useQuery({
    queryKey: ["restaurant"],
    queryFn: () => callApi<Restaurant>("/restaurant"),
  });
}

/** Days and times as people in the restaurant see them, wherever the owner is now. */
export function useTimes() {
  const timeZone = useRestaurant().data?.timezone;
  const show = (options: Intl.DateTimeFormatOptions) => (moment: string) =>
    timeZone
      ? new Intl.DateTimeFormat("en-IN", { ...options, timeZone }).format(new Date(moment))
      : "";
  return {
    ready: timeZone !== undefined,
    day: show({ weekday: "long", day: "numeric", month: "long" }),
    time: show({ hour: "numeric", minute: "2-digit" }),
  };
}

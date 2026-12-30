import type { Category } from "@/features/feedback/api";
import { CATEGORIES } from "@/features/feedback/words";
import type { Answer, Numbers } from "./api";

type Wanted = Pick<Numbers, "sentiment" | "topics" | "categories">;

/** What was counted, for example "complained about coffee or filter coffee". */
export function describe({ sentiment, topics, categories }: Wanted): string {
  const things = topics.length ? topics : categories.map((area) => `“${areaName(area)}”`);
  if (things.length === 0) return WITHOUT_THING[sentiment ?? "all"];
  const list = new Intl.ListFormat("en", { type: "disjunction" }).format(things);
  return `${WITH_THING[sentiment ?? "all"]} ${list}`;
}

export function areaName(area: Category): string {
  return CATEGORIES[area];
}

const WITH_THING = {
  negative: "complained about",
  positive: "liked something about",
  neutral: "said something neutral about",
  all: "talked about",
};

const WITHOUT_THING = {
  negative: "had a complaint",
  positive: "said something good",
  neutral: "said something neutral",
  all: "gave feedback",
};

/** The answer when there is nothing to show. The other outcomes have numbers or points. */
export const NO_ANSWER: Record<Exclude<Answer["outcome"], "answered" | "only_sources">, string> = {
  no_feedback:
    "No customer talked about this in these days. You can ask about a longer time, like “since we opened”.",
  not_about_feedback:
    "This page only knows what your customers said. Ask what they liked, what they complained about, or how many did.",
  not_understood:
    "It is not clear what to look for. Ask again in other words, with one thing and one time, like “How many complained about the bill last week?”.",
};

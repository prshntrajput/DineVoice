"use client";

import { useSearchParams } from "next/navigation";
import { LimitNote } from "@/features/usage/LimitNote";
import { problemText } from "@/lib/api/problems";
import { ProblemNote } from "@/lib/ui";
import { useSummary } from "./api";
import { Days } from "./Days";
import { Headline } from "./Headline";
import { TopicList } from "./TopicList";

const PERIODS = [7, 30, 90];

/** The first page of the owner: how is it going, and what should I look at? */
export function Overview() {
  const days = usePeriod();
  const summary = useSummary(days);
  return (
    <>
      <h1 className="sr-only">Home</h1>
      <LimitNote />
      <fieldset className="mb-8 flex flex-wrap gap-2">
        <legend className="sr-only">Period</legend>
        {PERIODS.map((period) => (
          <label
            key={period}
            className="cursor-pointer rounded-md border border-input bg-card px-3 py-1.5 text-sm font-medium shadow-sm sm:px-4 sm:text-base has-checked:border-primary has-checked:bg-primary has-checked:text-primary-foreground has-focus-visible:outline-3 has-focus-visible:outline-offset-3 has-focus-visible:outline-ring"
          >
            <input
              type="radio"
              name="period"
              checked={period === days}
              onChange={() => window.history.replaceState(null, "", `?days=${period}`)}
              className="sr-only"
            />
            Last {period} days
          </label>
        ))}
      </fieldset>
      <ProblemNote text={summary.error ? problemText(summary.error) : ""} />
      {summary.data && (
        <div className="space-y-14">
          <Headline summary={summary.data} days={days} />
          {summary.data.now.feedbacks > 0 && (
            <div className="grid gap-x-14 gap-y-10 lg:grid-cols-2">
              <TopicList
                title="What customers complain about"
                empty="No complaints in this time."
                sentiment="negative"
                topics={summary.data.complaints}
                summary={summary.data}
              />
              <TopicList
                title="What customers like"
                empty="No praise in this time."
                sentiment="positive"
                topics={summary.data.praise}
                summary={summary.data}
              />
            </div>
          )}
          <Days days={days} />
        </div>
      )}
    </>
  );
}

/** It lives in the address, like the filters of the list. */
function usePeriod(): number {
  const wanted = Number(useSearchParams().get("days"));
  return PERIODS.includes(wanted) ? wanted : PERIODS[0];
}

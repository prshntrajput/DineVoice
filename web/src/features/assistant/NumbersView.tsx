import Link from "next/link";
import { DaysChart } from "@/features/analytics/DaysChart";
import { NotRead } from "@/features/analytics/Headline";
import { ShareBar } from "@/features/analytics/ShareBar";
import {
  compareShares,
  countDays,
  daysBefore,
  linkToProof,
  showDay,
} from "@/features/analytics/numbers";
import type { Filters } from "@/features/feedback/api";
import type { Numbers } from "./api";
import { areaName, describe } from "./words";

/** Everything here was counted by our database, and nothing by the AI. */
export function NumbersView({ numbers }: { numbers: Numbers }) {
  const { now, before, show, sentiment } = numbers;
  const wanted: Partial<Filters> = {
    sentiment: sentiment ?? "",
    category: numbers.categories,
    aspect: numbers.topics,
  };
  // "How many customers gave feedback?" "66 of 66" would be a strange answer.
  const isEverybody = !sentiment && !numbers.topics.length && !numbers.categories.length;
  return (
    <section className="space-y-4">
      <div>
        <p className="text-3xl leading-tight font-bold">
          <Link
            href={linkToProof(now, wanted)}
            className="underline decoration-steel-dark decoration-4 underline-offset-8"
          >
            {isEverybody ? now.matching : `${now.matching} of ${now.feedbacks}`}
          </Link>{" "}
          {now.feedbacks === 1 ? "customer" : "customers"} {describe(numbers)}
        </p>
        {before && (
          <p className="mt-3">
            {isEverybody
              ? `${daysBefore(countDays(now))}, it was ${before.matching}.`
              : compareShares(
                  { part: now.matching, whole: now.feedbacks },
                  { part: before.matching, whole: before.feedbacks },
                  countDays(now),
                )}
          </p>
        )}
        <NotRead count={numbers.not_read} />
      </div>
      {show === "top_topics" && (
        <ul className="space-y-1">
          {numbers.top_topics.map((topic) => (
            <li key={topic.name}>
              <ShareBar
                name={topic.name}
                href={linkToProof(now, { ...wanted, aspect: [topic.name] })}
                part={topic.now}
                whole={now.feedbacks}
                sentiment={sentiment}
                note={
                  before?.feedbacks
                    ? `${topic.before} of ${before.feedbacks} in the time before`
                    : undefined
                }
              />
            </li>
          ))}
        </ul>
      )}
      {show === "by_category" && (
        <ul className="space-y-1">
          {numbers.by_category.map((area) => (
            <li key={area.name}>
              <ShareBar
                name={areaName(area.name)}
                href={linkToProof(now, { ...wanted, category: [area.name] })}
                part={area.now}
                whole={now.feedbacks}
                sentiment={sentiment}
              />
            </li>
          ))}
        </ul>
      )}
      {show === "by_day" && <DayByDay numbers={numbers} />}
    </section>
  );
}

function DayByDay({ numbers: { by_day, ...numbers } }: { numbers: Numbers }) {
  const most = Math.max(...by_day.map(({ matching }) => matching));
  const busiest = by_day.filter(({ matching }) => matching === most);
  const what = describe(numbers);
  return (
    <>
      {most > 0 && busiest.length === 1 && (
        <p>
          The most on {showDay(busiest[0].day, "long")}: {most} of {busiest[0].feedbacks}.
        </p>
      )}
      <DaysChart
        days={by_day}
        name={what[0].toUpperCase() + what.slice(1)}
        sentiment={numbers.sentiment}
      />
    </>
  );
}

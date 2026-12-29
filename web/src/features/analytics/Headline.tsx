import Link from "next/link";
import type { Counts } from "./api";
import { linkToProof, percent } from "./numbers";

type Props = { summary: { now: Counts; before: Counts; not_read: number }; days: number };

/** The most important fact as a sentence. Count and share together, so 1 of 2 can't look big. */
export function Headline({ summary, days }: Props) {
  const { now, before, not_read } = summary;
  return (
    <section>
      {now.feedbacks === 0 ? (
        <h2 className="text-3xl font-bold">No feedback in the last {days} days.</h2>
      ) : (
        <>
          <h2 className="text-4xl sm:text-5xl leading-tight font-bold">
            <Link
              href={linkToProof(now, { sentiment: "negative" })}
              className="underline decoration-beet decoration-4 underline-offset-8"
            >
              {now.with_complaint} of {now.feedbacks}
            </Link>{" "}
            {now.feedbacks === 1 ? "customer" : "customers"} had a complaint
          </h2>
          <p className="mt-4 text-xl">{compare(now, before, "with_complaint", days)}</p>
          <p className="mt-1 text-xl">
            <Link
              href={linkToProof(now, { sentiment: "positive" })}
              className="underline decoration-leaf decoration-2 underline-offset-4"
            >
              {now.with_praise} of {now.feedbacks}
            </Link>{" "}
            said something good. {compare(now, before, "with_praise", days)}
          </p>
        </>
      )}
      {not_read > 0 && (
        <p className="mt-3">
          {not_read} more {not_read === 1 ? "is" : "are"} not counted, because nobody could read{" "}
          {not_read === 1 ? "it" : "them"} yet.
        </p>
      )}
    </section>
  );
}

function compare(
  now: Counts,
  before: Counts,
  what: "with_complaint" | "with_praise",
  days: number,
): string {
  const share = `That is ${percent(now[what], now.feedbacks)}.`;
  if (before.feedbacks === 0) return `${share} There was no feedback in the ${days} days before.`;
  const old = `${before[what]} of ${before.feedbacks}`;
  return `${share} In the ${days} days before, it was ${percent(before[what], before.feedbacks)} (${old}).`;
}

import Link from "next/link";
import type { Counts } from "./api";
import { compareShares, linkToProof } from "./numbers";

type Props = { summary: { now: Counts; before: Counts; not_read: number }; days: number };

/** The most important fact as a sentence. Count and share together, so 1 of 2 can't look big. */
export function Headline({ summary, days }: Props) {
  const { now, before, not_read } = summary;
  const compare = (what: "with_complaint" | "with_praise") =>
    compareShares(
      { part: now[what], whole: now.feedbacks },
      { part: before[what], whole: before.feedbacks },
      days,
    );
  return (
    <section>
      {now.feedbacks === 0 ? (
        <h2 className="text-3xl font-bold">No feedback in the last {days} days.</h2>
      ) : (
        <>
          <h2 className="text-4xl sm:text-5xl leading-tight font-bold">
            <Link
              href={linkToProof(now, { sentiment: "negative" })}
              className="underline decoration-destructive decoration-4 underline-offset-8"
            >
              {now.with_complaint} of {now.feedbacks}
            </Link>{" "}
            {now.feedbacks === 1 ? "customer" : "customers"} had a complaint
          </h2>
          <p className="mt-4 text-xl">{compare("with_complaint")}</p>
          <p className="mt-1 text-xl">
            <Link
              href={linkToProof(now, { sentiment: "positive" })}
              className="underline decoration-accent decoration-2 underline-offset-4"
            >
              {now.with_praise} of {now.feedbacks}
            </Link>{" "}
            said something good. {compare("with_praise")}
          </p>
        </>
      )}
      <NotRead count={not_read} />
    </section>
  );
}

export function NotRead({ count }: { count: number }) {
  if (count === 0) return null;
  return (
    <p className="mt-3">
      {count} more {count === 1 ? "is" : "are"} not counted, because nobody could read{" "}
      {count === 1 ? "it" : "them"} yet.
    </p>
  );
}

import Link from "next/link";
import type { Sentiment } from "@/features/feedback/api";
import type { Summary, Topic } from "./api";
import { linkToProof } from "./numbers";

const LOOKS = {
  negative: { bar: "bg-beet", rest: "bg-beet/15" },
  positive: { bar: "bg-leaf", rest: "bg-leaf/15" },
};

type Props = {
  title: string;
  empty: string;
  sentiment: Exclude<Sentiment, "neutral">;
  topics: Topic[];
  summary: Summary;
};

/** Red and green are never in one chart, because many people can't tell them apart. */
export function TopicList({ title, empty, sentiment, topics, summary }: Props) {
  const { now, before } = summary;
  return (
    <section>
      <h2 className="text-2xl font-bold">{title}</h2>
      {topics.length === 0 && <p className="mt-3">{empty}</p>}
      <ul className="mt-3 space-y-1">
        {topics.map((topic) => (
          <li key={topic.name}>
            <Link
              href={linkToProof(now, { sentiment, aspect: topic.name })}
              className="-mx-2 block rounded-md px-2 py-2 hover:bg-steel/40"
            >
              <span className="flex items-baseline justify-between gap-4">
                <span className="font-semibold break-words">{topic.name}</span>
                <span className="shrink-0">
                  {topic.now} of {now.feedbacks}
                </span>
              </span>
              {/* The full length is all customers. So a short bar really is a small problem. */}
              <span className={`mt-1 block h-3 rounded-sm ${LOOKS[sentiment].rest}`}>
                <span
                  className={`block h-3 rounded-sm ${LOOKS[sentiment].bar}`}
                  style={{ width: `${(100 * topic.now) / now.feedbacks}%` }}
                />
              </span>
              <span className="mt-1 block text-base">
                {before.feedbacks > 0
                  ? `${topic.before} of ${before.feedbacks} in the time before`
                  : "No feedback in the time before"}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

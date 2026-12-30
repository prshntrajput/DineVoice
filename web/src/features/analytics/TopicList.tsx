import type { Sentiment } from "@/features/feedback/api";
import type { Summary, Topic } from "./api";
import { linkToProof } from "./numbers";
import { ShareBar } from "./ShareBar";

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
            <ShareBar
              name={topic.name}
              href={linkToProof(now, { sentiment, aspect: [topic.name] })}
              part={topic.now}
              whole={now.feedbacks}
              sentiment={sentiment}
              note={
                before.feedbacks > 0
                  ? `${topic.before} of ${before.feedbacks} in the time before`
                  : "No feedback in the time before"
              }
            />
          </li>
        ))}
      </ul>
    </section>
  );
}

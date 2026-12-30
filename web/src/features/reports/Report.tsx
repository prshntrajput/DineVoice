"use client";

import Link from "next/link";
import { Headline } from "@/features/analytics/Headline";
import { linkToProof, showWeek } from "@/features/analytics/numbers";
import { PointTag } from "@/features/feedback/PointTag";
import { Quotes } from "@/features/feedback/Quotes";
import type { Sentiment } from "@/features/feedback/api";
import { useTimes } from "@/features/feedback/times";
import { problemText } from "@/lib/api/problems";
import { ProblemNote } from "@/lib/ui";
import { useReport, type TopicInReport, type WeeklyReport } from "./api";

export function Report({ id }: { id: string }) {
  const report = useReport(id);
  return (
    <>
      <Link href="/dashboard/reports" className="underline underline-offset-4">
        All reports
      </Link>
      <ProblemNote text={report.error ? problemText(report.error) : ""} />
      {report.data && <Loaded report={report.data} />}
    </>
  );
}

function Loaded({ report }: { report: WeeklyReport }) {
  const { day } = useTimes();
  return (
    <>
      <h1 className="mt-4 text-2xl font-bold">{showWeek(report.now, "long")}</h1>
      <p className="mb-8">Counted on {day(report.created_at)}</p>
      {report.now.feedbacks > 0 ? (
        <Headline summary={report} days={7} />
      ) : (
        <p className="text-xl">
          {report.not_read} came in, but nobody could read {report.not_read === 1 ? "it" : "them"}.
        </p>
      )}
      <Words report={report} />
      {report.now.feedbacks > 0 && (
        <div className="mt-12 grid gap-x-14 gap-y-12 lg:grid-cols-2">
          <Topics
            title="Top complaints"
            empty="No complaints in this week."
            sentiment="negative"
            topics={report.complaints}
            report={report}
          />
          <Topics
            title="What customers liked"
            empty="No praise in this week."
            sentiment="positive"
            topics={report.praise}
            report={report}
          />
        </div>
      )}
    </>
  );
}

// "done" is missing here, because then the text itself is shown.
const WHY_NO_WORDS: Record<Exclude<WeeklyReport["words_status"], "done">, string> = {
  waiting: "The summary is not written yet. The numbers here are already final.",
  too_few: "Fewer than 5 customers could be counted. That is too few for a summary.",
  failed: "The AI could not write a summary that fits the numbers. So here are only the numbers.",
};

function Words({ report }: { report: WeeklyReport }) {
  if (report.words_status !== "done") {
    return <p className="mt-8 max-w-[60ch]">{WHY_NO_WORDS[report.words_status]}</p>;
  }
  return (
    <section className="mt-8 max-w-[60ch] rounded-lg border bg-card p-5 text-card-foreground shadow-sm">
      <h2 className="font-bold">Summary, written by AI</h2>
      <p className="mt-1 text-xl">{report.overall}</p>
    </section>
  );
}

type TopicsProps = {
  title: string;
  empty: string;
  sentiment: Exclude<Sentiment, "neutral">;
  topics: TopicInReport[];
  report: WeeklyReport;
};

function Topics({ title, empty, sentiment, topics, report }: TopicsProps) {
  const { now, before } = report;
  return (
    <section>
      <h2 className="text-2xl font-bold">{title}</h2>
      {topics.length === 0 && <p className="mt-3">{empty}</p>}
      <ol className="mt-4 space-y-8">
        {topics.map((topic) => (
          <li key={topic.name}>
            <h3 className="flex flex-wrap items-baseline gap-x-3">
              <PointTag sentiment={sentiment} text={topic.name} />
              <Link
                href={linkToProof(now, { sentiment, aspect: [topic.name] })}
                className="font-bold underline underline-offset-4"
              >
                {topic.now} of {now.feedbacks} customers
              </Link>
            </h3>
            {before.feedbacks > 0 && (
              <p className="mt-1 text-base">
                {topic.before} of {before.feedbacks} in the week before
              </p>
            )}
            {topic.sentence && <p className="mt-2 text-xl">{topic.sentence}</p>}
            <Quotes quotes={topic.examples} />
          </li>
        ))}
      </ol>
    </section>
  );
}

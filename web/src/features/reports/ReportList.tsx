"use client";

import Link from "next/link";
import { showWeek } from "@/features/analytics/numbers";
import { problemText } from "@/lib/api/problems";
import { ProblemNote } from "@/lib/ui";
import { useReports, type ReportInList } from "./api";

export function ReportList() {
  const reports = useReports();
  return (
    <>
      <h1 className="text-4xl font-bold">Weekly reports</h1>
      <p className="mt-2">A new one comes every Monday morning, for the week before.</p>
      <ProblemNote text={reports.error ? problemText(reports.error) : ""} />
      {reports.data?.length === 0 && (
        <p className="mt-8 text-xl">
          There is no report yet. The first one comes on the Monday after your first feedback.
        </p>
      )}
      <ul className="mt-8 max-w-2xl">
        {reports.data?.map((report) => (
          <li key={report.id} className="border-t-2 border-steel last:border-b-2">
            <Link
              href={`/dashboard/reports/${report.id}`}
              className="flex flex-wrap items-baseline justify-between gap-x-6 px-2 py-4 hover:bg-steel/40"
            >
              <span className="text-xl font-bold">{showWeek(report)}</span>
              <span>{inShort(report)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

function inShort({ feedbacks, with_complaint }: ReportInList): string {
  if (feedbacks === 0) return "Nothing could be read";
  return `${with_complaint} of ${feedbacks} had a complaint`;
}

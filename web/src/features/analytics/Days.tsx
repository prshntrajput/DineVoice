"use client";

import { useState } from "react";
import type { Category } from "@/features/feedback/api";
import { CATEGORIES } from "@/features/feedback/words";
import { problemText } from "@/lib/api/problems";
import { ProblemNote, Select } from "@/lib/ui";
import { useTrend } from "./api";
import { DaysChart } from "./DaysChart";
import { showDay } from "./numbers";

/** How it changes from day to day, for all complaints or for one category. */
export function Days({ days }: { days: number }) {
  const [category, setCategory] = useState<Category | "">("");
  const trend = useTrend(days, category);
  return (
    <section>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h2 className="text-2xl font-bold">Day by day</h2>
        <div className="w-60 text-base">
          <Select
            label="Complaints about"
            value={category}
            options={{ "": "Everything", ...CATEGORIES }}
            onChange={setCategory}
          />
        </div>
      </div>
      <ProblemNote text={trend.error ? problemText(trend.error) : ""} />
      {trend.data && (
        <div className="mt-4">
          <DaysChart days={trend.data.days} />
          <details className="mt-3">
            <summary className="cursor-pointer underline underline-offset-4">
              Show as a table
            </summary>
            <table className="mt-3 tabular-nums">
              <thead>
                <tr className="border-b-2 border-ink text-left">
                  <th className="py-1 pr-8">Day</th>
                  <th className="py-1 pr-8">Feedback</th>
                  <th className="py-1">With a complaint</th>
                </tr>
              </thead>
              <tbody>
                {trend.data.days.toReversed().map(({ day, feedbacks, with_complaint }) => (
                  <tr key={day} className="border-b border-steel">
                    <td className="py-1 pr-8">{showDay(day)}</td>
                    <td className="py-1 pr-8">{feedbacks}</td>
                    <td className="py-1">{with_complaint}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </div>
      )}
    </section>
  );
}

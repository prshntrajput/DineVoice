"use client";

import { useState } from "react";
import type { Category } from "@/features/feedback/api";
import { CATEGORIES } from "@/features/feedback/words";
import { problemText } from "@/lib/api/problems";
import { ProblemNote, Select } from "@/lib/ui";
import { useTrend } from "./api";
import { DaysChart } from "./DaysChart";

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
          <DaysChart
            days={trend.data.days.map(({ with_complaint, ...day }) => ({
              ...day,
              matching: with_complaint,
            }))}
            name="With a complaint"
            sentiment="negative"
          />
        </div>
      )}
    </section>
  );
}

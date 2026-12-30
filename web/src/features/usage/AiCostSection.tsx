"use client";

import { Section } from "@/features/settings/Section";
import { problemText } from "@/lib/api/problems";
import { ProblemNote } from "@/lib/ui";
import { useAiCost, type AiCost, type Step } from "./api";

const WORK: Record<Step, string> = {
  transcription: "Turning voices into text",
  extraction: "Finding the points in a text",
  embedding: "Preparing feedback for questions",
  search_question: "Searching for your questions",
  weekly_report: "Writing the weekly reports",
  assistant_plan: "Understanding your questions",
  assistant_answer: "Writing answers",
};

const RUPEES = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const SMALLEST = 0.01; // our API rounds to this

/** Money, so only the owner sees it. */
export function AiCostSection() {
  const cost = useAiCost();
  return (
    <Section
      title="Cost of the AI"
      about="What the AI has used, without tax. When a day reaches its limit, new recordings are still saved, and the AI reads them the next day."
    >
      <ProblemNote text={cost.error ? problemText(cost.error) : ""} />
      {cost.data && <Cost cost={cost.data} />}
    </Section>
  );
}

function Cost({ cost }: { cost: AiCost }) {
  const { rupees_today, rupees_per_day, rupees, feedbacks, steps } = cost;
  return (
    <>
      <p className="text-xl">
        <strong>{RUPEES.format(rupees_today)}</strong> today. The limit is{" "}
        {RUPEES.format(rupees_per_day)} a day.
      </p>
      <p className="text-xl">
        <strong>{RUPEES.format(rupees)}</strong> this month, for {feedbacks}{" "}
        {feedbacks === 1 ? "recording" : "recordings"}.
      </p>
      {steps.length > 0 && (
        <table className="w-full text-left">
          <caption className="pb-2 text-left font-bold">This month, for each kind of work</caption>
          <thead>
            <tr className="border-b-2 border-ink">
              <th className="py-1 pr-4">Work</th>
              <th className="py-1 pr-4 text-right">Times</th>
              <th className="py-1 text-right">Cost</th>
            </tr>
          </thead>
          <tbody>
            {steps.map(({ step, calls, failed, rupees }) => (
              <tr key={step} className="border-b border-steel-dark align-baseline">
                <th className="py-2 pr-4 font-normal">
                  {WORK[step]}
                  {failed > 0 && <span className="block text-base">{failed} did not work</span>}
                </th>
                <td className="py-2 pr-4 text-right tabular-nums">{calls}</td>
                <td className="py-2 text-right tabular-nums">
                  {rupees < SMALLEST && "under "}
                  {RUPEES.format(Math.max(rupees, SMALLEST))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

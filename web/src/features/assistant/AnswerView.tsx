import { showDay, showPeriod } from "@/features/analytics/numbers";
import { Quotes } from "@/features/feedback/Quotes";
import type { Answer } from "./api";
import { NumbersView } from "./NumbersView";
import { NO_ANSWER } from "./words";

export function AnswerView({ answer }: { answer: Answer }) {
  const { outcome, numbers, points, sources } = answer;
  const hasFoundNothing = outcome !== "answered" && outcome !== "only_sources";
  // "0 of 66 customers" says more than "nobody".
  const counted = numbers && numbers.now.feedbacks > 0 ? numbers : null;
  return (
    <div className="space-y-6">
      <Days answer={answer} />
      {counted && <NumbersView numbers={counted} />}
      {hasFoundNothing && !counted && (
        <p className="max-w-[60ch] text-xl">{NO_ANSWER[outcome]}</p>
      )}
      {answer.could_not_count && sources.length > 0 && (
        <p>There is no exact number for this, because no topic in your feedback has this name.</p>
      )}
      {points.length > 0 && <Reasons answer={answer} />}
      {outcome === "only_sources" && (
        <section>
          <p>The AI could not write an answer that fits. Here is what customers said:</p>
          <Quotes quotes={sources} />
        </section>
      )}
      {outcome === "answered" && answer.no_reasons && (
        <p>Nobody said more about this, so there is no reason to show.</p>
      )}
    </div>
  );
}

/** The days show the owner how we understood "last month". */
function Days({ answer: { from_day, to_day } }: { answer: Answer }) {
  if (!to_day) return null;
  return (
    <p className="font-semibold">
      {from_day
        ? showPeriod({ from_day, to_day })
        : `Everything until ${showDay(to_day, "long")} ${to_day.slice(0, 4)}`}
    </p>
  );
}

/** Each sentence of the AI stands right above the words of the customers behind it. */
function Reasons({ answer: { points, sources } }: { answer: Answer }) {
  return (
    <section>
      <h3 className="font-bold">What customers said, written by AI</h3>
      <ul className="mt-3 space-y-7">
        {points.map((point) => (
          <li key={point.text}>
            <p className="max-w-[60ch] text-xl">{point.text}</p>
            <Quotes quotes={sources.filter(({ number }) => point.sources.includes(number))} />
          </li>
        ))}
      </ul>
    </section>
  );
}

import type { Sentiment } from "./api";
import { SENTIMENTS } from "./words";

const LOOKS: Record<Sentiment, { sign: string; colors: string }> = {
  negative: { sign: "−", colors: "bg-beet text-white" },
  positive: { sign: "+", colors: "bg-leaf text-white" },
  neutral: { sign: "=", colors: "bg-steel text-ink" },
};

/** Colour and sign, because about 1 in 12 men can't tell red from green. */
export function PointTag({ sentiment, text }: { sentiment: Sentiment; text: string }) {
  const { sign, colors } = LOOKS[sentiment];
  // More space above than below, because the letters of our font sit high in their line.
  return (
    <span className={`inline-block rounded-md px-2 pt-1.5 text-base font-semibold ${colors}`}>
      <span aria-hidden="true" className="mr-1.5">
        {sign}
      </span>
      <span className="sr-only">{SENTIMENTS[sentiment]}: </span>
      {text}
    </span>
  );
}

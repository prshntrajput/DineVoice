import type { Sentiment } from "./api";
import { SENTIMENTS } from "./words";

const LOOKS: Record<Sentiment, { sign: string; colors: string }> = {
  negative: { sign: "−", colors: "border-destructive/50 bg-destructive/15" },
  positive: { sign: "+", colors: "border-accent/60 bg-accent/20" },
  neutral: { sign: "=", colors: "bg-muted/40" },
};

/** Colour and sign, because about 1 in 12 men can't tell red from green. */
export function PointTag({ sentiment, text }: { sentiment: Sentiment; text: string }) {
  const { sign, colors } = LOOKS[sentiment];
  return (
    <span className={`inline-block rounded-md border px-2 py-0.5 text-base font-semibold ${colors}`}>
      <span aria-hidden="true" className="mr-1.5">
        {sign}
      </span>
      <span className="sr-only">{SENTIMENTS[sentiment]}: </span>
      {text}
    </span>
  );
}

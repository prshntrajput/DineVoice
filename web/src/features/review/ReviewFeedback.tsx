"use client";

import { useMemo, useState } from "react";
import type { FeedbackDetail } from "@/features/feedback/api";
import { AudioPlayer } from "@/features/feedback/AudioPlayer";
import { PointTag } from "@/features/feedback/PointTag";
import { CATEGORIES } from "@/features/feedback/words";
import type { Correction } from "./api";
import { FinishForm } from "./FinishForm";
import { EMPTY_POINT, PointForm, type PointText } from "./PointForm";
import { QuotePicker } from "./QuotePicker";
import { cutIntoTokens, quoteFrom, type Range } from "./words";

const MOST_POINTS = 15;

type ReadyPoint = { range: Range; point: Correction["observations"][number] };
/** The point in the form. "place" says where it goes in the list when it is ready. */
type Draft = { range: Range; place: number; text: PointText };

/** A person does the AI's work: choose the customer's words, then say what they mean. */
export function ReviewFeedback({ feedback }: { feedback: FeedbackDetail }) {
  const tokens = useMemo(() => cutIntoTokens(feedback.transcript), [feedback.transcript]);
  const [ready, setReady] = useState<ReadyPoint[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const quote = draft ? quoteFrom(feedback.transcript, tokens, draft.range) : "";

  function tap(place: number) {
    if (!draft) {
      if (ready.length === MOST_POINTS) return;
      const range = { first: place, last: place };
      setDraft({ range, place: ready.length, text: EMPTY_POINT });
      return;
    }
    // One word is chosen: this is the other end. More than one: the manager starts again.
    const { first, last } = draft.range;
    const range = first === last ? { first, last: place } : { first: place, last: place };
    setDraft({ ...draft, range });
  }

  function keep({ range, place, text }: Draft) {
    const { sentiment, category } = text;
    if (!sentiment || !category) return; // the browser asks for both before we get here
    const point = {
      sentiment,
      category,
      aspect: text.aspect.trim(),
      observation: text.observation.trim(),
      evidence: quote,
    };
    setReady([...ready.slice(0, place), { range, point }, ...ready.slice(place + 1)]);
    setDraft(null);
  }

  return (
    <div className="mt-8 grid items-start gap-10 lg:grid-cols-[3fr_2fr]">
      <section>
        <h2 className="text-2xl font-bold">What the customer said</h2>
        <p className="mt-2">
          {ready.length === MOST_POINTS
            ? `${MOST_POINTS} points are enough. Save them now.`
            : "Tap the first and the last word of something they said about the restaurant."}
        </p>
        <QuotePicker
          tokens={tokens}
          chosen={draft?.range ?? null}
          used={ready.map(({ range }) => range)}
          onTap={tap}
        />
        {feedback.has_audio && <AudioPlayer id={feedback.id} seconds={feedback.audio_seconds} />}
      </section>
      <section className="space-y-5">
        <h2 className="text-2xl font-bold">What it means</h2>
        <ul className="space-y-3">
          {ready.map(({ range, point }, place) => (
            <li key={place} className="rounded-lg border bg-card p-4 text-card-foreground shadow-sm">
              <PointTag sentiment={point.sentiment} text={point.aspect} />
              <p className="mt-2 font-semibold">{point.observation}</p>
              <p className="mt-1">“{point.evidence}”</p>
              <p className="mt-2 text-base">{CATEGORIES[point.category]}</p>
              {!draft && (
                <div className="mt-2 flex gap-5">
                  <button
                    aria-label={`Change ${point.aspect}`}
                    onClick={() => setDraft({ range, place, text: point })}
                    className="underline underline-offset-4"
                  >
                    Change
                  </button>
                  <button
                    aria-label={`Remove ${point.aspect}`}
                    onClick={() => setReady(ready.filter((_, other) => other !== place))}
                    className="underline underline-offset-4"
                  >
                    Remove
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
        {draft ? (
          <PointForm
            quote={quote}
            text={draft.text}
            onChange={(text) => setDraft({ ...draft, text })}
            onReady={() => keep(draft)}
            onCancel={() => setDraft(null)}
          />
        ) : (
          <FinishForm feedbackId={feedback.id} points={ready.map(({ point }) => point)} />
        )}
      </section>
    </div>
  );
}

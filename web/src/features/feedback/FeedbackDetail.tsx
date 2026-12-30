"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ReviewFeedback } from "@/features/review/ReviewFeedback";
import { problemText } from "@/lib/api/problems";
import { ProblemNote } from "@/lib/ui";
import { getFeedback, type FeedbackDetail as Detail, type Point } from "./api";
import { AudioPlayer } from "./AudioPlayer";
import { DeleteFeedback } from "./DeleteFeedback";
import { PointTag } from "./PointTag";
import { useTimes } from "./times";
import { cutIntoPieces } from "./transcript";
import { TryAgain } from "./TryAgain";
import { CATEGORIES, STATUSES } from "./words";

const LOOK_AGAIN_MS = 3_000;

export function FeedbackDetail({ id }: { id: string }) {
  const feedback = useQuery({
    queryKey: ["feedback", id],
    queryFn: () => getFeedback(id),
    // While the AI is working, the result can come at any moment.
    refetchInterval: ({ state }) =>
      ["queued", "processing"].includes(state.data?.status ?? "") ? LOOK_AGAIN_MS : false,
  });
  return (
    <>
      <Link href="/dashboard/feedback" className="underline underline-offset-4">
        All feedback
      </Link>
      <ProblemNote text={feedback.error ? problemText(feedback.error) : ""} />
      {feedback.data && <Loaded feedback={feedback.data} />}
    </>
  );
}

function Loaded({ feedback }: { feedback: Detail }) {
  const { day, time } = useTimes();
  return (
    <>
      <h1 className="mt-4 text-4xl font-bold">{day(feedback.created_at)}</h1>
      <p className="mt-1">
        {time(feedback.created_at)} on {feedback.tablet}
      </p>
      {feedback.status !== "done" && (
        <p className="mt-4 text-xl font-bold">{STATUSES[feedback.status]}</p>
      )}
      {feedback.status === "failed" && hasSomethingToRead(feedback) && (
        <TryAgain id={feedback.id} />
      )}
      {feedback.status === "needs_review" ? (
        <ReviewFeedback feedback={feedback} />
      ) : (
        <WordsAndPoints feedback={feedback} />
      )}
      <DeleteFeedback id={feedback.id} />
    </>
  );
}

/** After 30 days the recording is gone, but the AI can still read a text that we have. */
function hasSomethingToRead({ has_audio, transcript }: Detail): boolean {
  return has_audio || transcript !== "";
}

function WordsAndPoints({ feedback }: { feedback: Detail }) {
  const [chosen, setChosen] = useState<string | null>(null);
  return (
    <div className="mt-8 grid items-start gap-10 lg:grid-cols-[3fr_2fr]">
      <section>
        <h2 className="text-2xl font-bold">What the customer said</h2>
        <Transcript feedback={feedback} chosen={chosen} onChoose={setChosen} />
        {feedback.has_audio && <AudioPlayer id={feedback.id} seconds={feedback.audio_seconds} />}
      </section>
      <section>
        <h2 className="text-2xl font-bold">What we understood</h2>
        {feedback.points.length === 0 && (
          <p className="mt-3">
            {feedback.status === "done" ? "No points about the restaurant." : "Nothing yet."}
          </p>
        )}
        <ul className="mt-3 space-y-3">
          {feedback.points.map((point) => (
            <li key={point.id}>
              <PointButton
                point={point}
                chosen={chosen === point.id}
                onChoose={() => setChosen(chosen === point.id ? null : point.id)}
              />
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

type PointButtonProps = { point: Point; chosen: boolean; onChoose: () => void };

function PointButton({ point, chosen, onChoose }: PointButtonProps) {
  return (
    <button
      type="button"
      aria-pressed={chosen}
      onClick={onChoose}
      className="block w-full rounded-lg border bg-card p-4 text-left text-card-foreground shadow-sm hover:border-primary aria-pressed:border-primary aria-pressed:bg-primary/10"
    >
      <PointTag sentiment={point.sentiment} text={point.aspect} />
      <span className="mt-2 block font-semibold">{point.observation}</span>
      <span className="mt-1 block">“{point.evidence}”</span>
      <span className="mt-2 block text-base">
        {CATEGORIES[point.category]}, {point.source === "ai" ? "found by AI" : "fixed by a manager"}
      </span>
    </button>
  );
}

type TranscriptProps = {
  feedback: Detail;
  chosen: string | null;
  onChoose: (pointId: string) => void;
};

/** The customer's words, with the proof of every point marked like with a text marker. */
function Transcript({ feedback, chosen, onChoose }: TranscriptProps) {
  const chosenMark = useRef<HTMLElement>(null);
  useEffect(() => {
    if (chosen) chosenMark.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [chosen]);

  if (!feedback.transcript) return <p className="mt-3">There is no text yet.</p>;
  return (
    <p className="mt-3 max-w-[60ch] text-2xl leading-loose whitespace-pre-line">
      {cutIntoPieces(feedback.transcript, feedback.points).map(({ text, pointIds }, number) => {
        if (pointIds.length === 0) return <span key={number}>{text}</span>;
        const isChosen = chosen !== null && pointIds.includes(chosen);
        return (
          <mark
            key={number}
            ref={isChosen ? chosenMark : undefined}
            data-chosen={isChosen}
            onClick={() => onChoose(pointIds[0])}
            className="cursor-pointer rounded-sm bg-primary/20 box-decoration-clone text-foreground data-[chosen=true]:bg-primary/45"
          >
            {text}
          </mark>
        );
      })}
    </p>
  );
}

"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { problemText, textFor } from "@/lib/api/problems";
import { Button, Field, ProblemNote } from "@/lib/ui";
import { sendCorrection, type Correction } from "./api";
import { isEnglish } from "./words";

const LONGEST_SUMMARY = 400;

type Props = { feedbackId: string; points: Correction["observations"] };

/** The last step. Without points, it means that nothing was said about the restaurant. */
export function FinishForm({ feedbackId, points }: Props) {
  const router = useRouter();
  const queries = useQueryClient();
  // null means: the manager did not touch it, so it follows the points.
  const [ownSummary, setOwnSummary] = useState<string | null>(null);
  const [isSure, setIsSure] = useState(false);
  const [problem, setProblem] = useState("");
  const saving = useMutation({
    mutationFn: (correction: Correction) => sendCorrection(feedbackId, correction),
    onSuccess: async () => {
      router.push("/dashboard/review");
      await queries.invalidateQueries({ queryKey: ["feedback"] });
    },
  });
  const summary = ownSummary ?? summaryOf(points);
  const busy = saving.isPending || saving.isSuccess;
  const note = problem || (saving.error ? problemText(saving.error) : "");

  function submit(event: FormEvent) {
    event.preventDefault();
    const found = isEnglish(summary) ? "" : textFor("not_in_english");
    setProblem(found);
    if (!found) saving.mutate({ summary: summary.trim(), observations: points });
  }

  if (points.length === 0) {
    return (
      <div className="space-y-4">
        <p>Did the customer say nothing about the restaurant? Then finish without points.</p>
        <ProblemNote text={note} />
        {isSure ? (
          <>
            <p className="font-semibold">You can&apos;t change it later.</p>
            <div className="flex flex-wrap gap-3">
              <Button busy={busy} onClick={() => saving.mutate({ summary: "", observations: [] })}>
                Yes, nothing about us
              </Button>
              <Button look="quiet" onClick={() => setIsSure(false)}>
                Back
              </Button>
            </div>
          </>
        ) : (
          <Button look="quiet" onClick={() => setIsSure(true)}>
            Finish without points
          </Button>
        )}
      </div>
    );
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <Field
        label="Summary for the list"
        value={summary}
        onChange={setOwnSummary}
        maxLength={LONGEST_SUMMARY}
        hint="Made from your sentences. Change it if you like."
      />
      <ProblemNote text={note} />
      <Button busy={busy}>Save and finish</Button>
      <p className="text-base">You can&apos;t change it later.</p>
    </form>
  );
}

function summaryOf(points: Correction["observations"]): string {
  const sentences = points.map(({ observation }) =>
    /[.!?]$/.test(observation) ? observation : `${observation}.`,
  );
  return sentences.join(" ").slice(0, LONGEST_SUMMARY);
}

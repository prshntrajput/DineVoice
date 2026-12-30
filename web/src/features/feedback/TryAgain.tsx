"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { problemText } from "@/lib/api/problems";
import { Button, ProblemNote } from "@/lib/ui";
import { tryAgain } from "./api";

/** For a recording that the AI could not read. Often only the internet was bad. */
export function TryAgain({ id }: { id: string }) {
  const queries = useQueryClient();
  const trying = useMutation({
    mutationFn: () => tryAgain(id),
    // Also after a "no": then somebody else was faster, and the page must show the news.
    onSettled: () => queries.invalidateQueries({ queryKey: ["feedback"] }),
  });
  return (
    <div className="mt-4 space-y-3">
      <p>Nothing is lost. The AI can try once more.</p>
      <ProblemNote text={trying.error ? problemText(trying.error) : ""} />
      <Button busy={trying.isPending} onClick={() => trying.mutate()}>
        Try again
      </Button>
    </div>
  );
}

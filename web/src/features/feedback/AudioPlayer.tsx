"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { problemText } from "@/lib/api/problems";
import { Button, ProblemNote } from "@/lib/ui";
import { getAudioLink } from "./api";

const LINK_WORKS_MS = 5 * 60 * 1000;

/** The link works for 5 minutes, so we ask for it only when someone really wants to listen. */
export function AudioPlayer({ id, seconds }: { id: string; seconds: number | null }) {
  const [wanted, setWanted] = useState(false);
  const [broken, setBroken] = useState(false);
  const link = useQuery({
    queryKey: ["feedback", id, "audio"],
    queryFn: () => getAudioLink(id),
    enabled: wanted,
    staleTime: Infinity, // a new link in the middle would start the recording again
    gcTime: 0,
  });

  function onAudioError() {
    // After a long pause the link is too old. A new link that fails has another reason, and
    // asking again and again would not help.
    const tooOld = Date.now() - link.dataUpdatedAt > LINK_WORKS_MS;
    if (tooOld) void link.refetch();
    else setBroken(true);
  }

  const problem = broken ? "This recording can't be played." : "";
  return (
    <div className="mt-6 space-y-3">
      <ProblemNote text={link.error ? problemText(link.error) : problem} />
      {link.data && !broken ? (
        <audio
          controls
          autoPlay
          src={link.data.url}
          onError={onAudioError}
          className="w-full max-w-md"
        />
      ) : (
        <Button look="quiet" busy={link.isFetching || broken} onClick={() => setWanted(true)}>
          Listen{seconds ? ` (${Math.round(seconds)} seconds)` : ""}
        </Button>
      )}
    </div>
  );
}

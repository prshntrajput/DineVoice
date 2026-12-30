"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { AskTwice } from "@/lib/AskTwice";

type Props = {
  name: string;
  warning: string;
  remove: () => Promise<void>;
  /** The list that has to be loaded again. */
  list: string;
  children: ReactNode;
};

/** One line in a list. It asks again before it removes something. */
export function RemoveRow({ name, warning, remove, list, children }: Props) {
  const queries = useQueryClient();
  const [asking, setAsking] = useState(false);
  const removing = useMutation({
    mutationFn: remove,
    onSuccess: () => queries.invalidateQueries({ queryKey: [list] }),
  });

  return (
    <li className="space-y-3 border-b border-steel-dark py-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>{children}</div>
        {!asking && (
          <button
            aria-label={`Remove ${name}`}
            onClick={() => setAsking(true)}
            className="underline underline-offset-4"
          >
            Remove
          </button>
        )}
      </div>
      {asking && (
        <AskTwice
          warning={warning}
          yes={`Yes, remove ${name}`}
          busy={removing.isPending}
          error={removing.error}
          onYes={() => removing.mutate()}
          onKeep={() => setAsking(false)}
        />
      )}
    </li>
  );
}

"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useMe } from "@/features/auth/useMe";
import { AskTwice } from "@/lib/AskTwice";
import { deleteFeedback } from "./api";

/** For the day when a customer asks for it. Our API refuses everybody but the owner. */
export function DeleteFeedback({ id }: { id: string }) {
  const isOwner = useMe().data?.role === "owner";
  const queries = useQueryClient();
  const router = useRouter();
  const [asking, setAsking] = useState(false);
  const deleting = useMutation({
    mutationFn: () => deleteFeedback(id),
    onSuccess: () => {
      // The lists that we have loaded still show it, so they must go too.
      queries.removeQueries({ queryKey: ["feedback", "list"] });
      void queries.invalidateQueries({ queryKey: ["feedback", "waiting"] });
      router.replace("/dashboard/feedback");
    },
  });

  if (!isOwner) return null;
  return (
    <div className="mt-14 max-w-[60ch] border-t border-steel-dark pt-5">
      {asking ? (
        <AskTwice
          warning="The recording, the text and all points of this customer will be gone. Nobody can bring them back."
          yes="Yes, delete it"
          busy={deleting.isPending || deleting.isSuccess}
          error={deleting.error}
          onYes={() => deleting.mutate()}
          onKeep={() => setAsking(false)}
        />
      ) : (
        <button onClick={() => setAsking(true)} className="underline underline-offset-4">
          Delete this feedback
        </button>
      )}
    </div>
  );
}

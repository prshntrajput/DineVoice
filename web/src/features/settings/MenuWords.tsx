"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { useRestaurant } from "@/features/feedback/times";
import { problemText } from "@/lib/api/problems";
import { Button, ProblemNote } from "@/lib/ui";
import { saveMenuWords } from "./api";
import { Section } from "./Section";

const MOST_WORDS = 50;
const LONGEST_WORD = 50;

export function MenuWords() {
  const id = useId();
  const queries = useQueryClient();
  const restaurant = useRestaurant();
  // null means: nothing changed yet, so show what is saved.
  const [draft, setDraft] = useState<string | null>(null);
  const saving = useMutation({
    mutationFn: saveMenuWords,
    onSuccess: async () => {
      await queries.invalidateQueries({ queryKey: ["restaurant"] });
      setDraft(null);
    },
  });
  if (!restaurant.data) return null;

  const text = draft ?? restaurant.data.menu_words.join("\n");
  const words = text
    .split(/[\n,]/)
    .map((word) => word.trim())
    .filter(Boolean);
  const problem = whatIsWrong(words) ?? (saving.error ? problemText(saving.error) : "");

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!whatIsWrong(words)) saving.mutate(words);
  }

  return (
    <Section
      title="Menu words"
      about="Dishes and names that are easy to hear wrongly, like ghee or kadhi. The computer listens for them in new recordings."
    >
      <form onSubmit={submit} className="space-y-4">
        <div>
          <label htmlFor={id} className="mb-1 block font-semibold">
            One word or dish on each line
          </label>
          <textarea
            id={id}
            rows={8}
            value={text}
            onChange={(event) => setDraft(event.target.value)}
            aria-describedby={`${id}-count`}
            className="w-full rounded-md border border-input bg-card px-3 py-2 focus:border-ring"
          />
          <p id={`${id}-count`} className="mt-1 text-sm">
            {words.length} of {MOST_WORDS}
          </p>
        </div>
        <ProblemNote text={problem} />
        <div className="flex items-center gap-4">
          <Button busy={saving.isPending}>Save menu words</Button>
          <p role="status">{saving.isSuccess && draft === null && "Saved."}</p>
        </div>
      </form>
    </Section>
  );
}

function whatIsWrong(words: string[]): string | null {
  if (words.length > MOST_WORDS) return `Only ${MOST_WORDS} fit. Keep the most difficult ones.`;
  const tooLong = words.find((word) => word.length > LONGEST_WORD);
  return tooLong ? `“${tooLong.slice(0, 20)}…” is too long. Write one dish on each line.` : null;
}

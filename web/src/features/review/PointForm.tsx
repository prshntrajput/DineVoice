"use client";

import { useState, type FormEvent } from "react";
import type { Category, Sentiment } from "@/features/feedback/api";
import { CATEGORIES, SENTIMENTS } from "@/features/feedback/words";
import { textFor } from "@/lib/api/problems";
import { Button, Field, ProblemNote, Select } from "@/lib/ui";
import { isEnglish } from "./words";

/** What the manager writes about one quote. An empty text means: not chosen yet. */
export type PointText = {
  sentiment: Sentiment | "";
  category: Category | "";
  aspect: string;
  observation: string;
};

export const EMPTY_POINT: PointText = {
  sentiment: "",
  category: "",
  aspect: "",
  observation: "",
};

const LONGEST_QUOTE = 500;

type Props = {
  quote: string;
  text: PointText;
  onChange: (text: PointText) => void;
  onReady: () => void;
  onCancel: () => void;
};

export function PointForm({ quote, text, onChange, onReady, onCancel }: Props) {
  const [problem, setProblem] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    const found = whatIsWrong(quote, text);
    setProblem(found);
    if (!found) onReady();
  }

  return (
    <form onSubmit={submit} className="space-y-4 rounded-lg border border-primary/40 bg-primary/10 p-4">
      <p>“{quote}”</p>
      <fieldset>
        <legend className="mb-1 font-semibold">How did the customer feel about it?</legend>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          {Object.entries(SENTIMENTS).map(([value, name]) => (
            <label key={value} className="flex items-center gap-2">
              <input
                type="radio"
                name="sentiment"
                required
                value={value}
                checked={text.sentiment === value}
                onChange={() => onChange({ ...text, sentiment: value as Sentiment })}
                className="size-5 accent-primary"
              />
              {name}
            </label>
          ))}
        </div>
      </fieldset>
      <Select
        label="About"
        required
        value={text.category}
        options={{ "": "Choose", ...CATEGORIES }}
        onChange={(category) => onChange({ ...text, category })}
      />
      <Field
        label="What exactly"
        value={text.aspect}
        onChange={(aspect) => onChange({ ...text, aspect })}
        maxLength={60}
        hint="In English and short, for example coffee or bill."
      />
      <Field
        label="One sentence in English"
        value={text.observation}
        onChange={(observation) => onChange({ ...text, observation })}
        maxLength={300}
        hint="Only what the customer said, for example: The coffee was cold."
      />
      <ProblemNote text={problem} />
      <div className="flex flex-wrap gap-3">
        <Button>Keep this point</Button>
        <Button look="quiet" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function whatIsWrong(quote: string, { aspect, observation }: PointText): string {
  if (quote.length > LONGEST_QUOTE) return "This quote is too long. Choose fewer words.";
  if (!aspect.trim() || !observation.trim()) return textFor("empty_text");
  if (!isEnglish(aspect) || !isEnglish(observation)) return textFor("not_in_english");
  return "";
}

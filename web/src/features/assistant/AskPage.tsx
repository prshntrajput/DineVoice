"use client";

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { problemText } from "@/lib/api/problems";
import { Button, Field, ProblemNote } from "@/lib/ui";
import { AnswerView } from "./AnswerView";
import { useConversation } from "./Conversation";

const EXAMPLES = [
  "What do customers complain about most?",
  "How many customers were unhappy with the service this month?",
  "Why are people unhappy?",
  "Logon ko sabse zyada kya pasand aaya?",
];
const LONGEST_QUESTION = 500; // the same as in our API

export function AskPage() {
  const { turns, open, ask, startNew } = useConversation();
  const isBusy = open !== null && open.error === null;
  const isNew = turns.length === 0 && open === null;
  const newest = useNewestInView(`${turns.length} answers, busy: ${isBusy}`);

  return (
    <div className="max-w-3xl">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-4xl font-bold">Ask about your feedback</h1>
        {!isNew && (
          <Button look="quiet" busy={isBusy} onClick={startNew}>
            New conversation
          </Button>
        )}
      </div>
      <p className="mt-3">
        Ask in English, Hindi or Hinglish. Every answer shows the feedback that it comes from.
      </p>

      {isNew && <Examples onChoose={ask} />}
      <ol aria-live="polite" className="mt-8 space-y-12">
        {turns.map(({ question, answer }, place) => (
          <Turn key={place} question={question} ref={newest}>
            <AnswerView answer={answer} />
          </Turn>
        ))}
        {open && (
          <Turn key={turns.length} question={open.question} ref={newest}>
            {isBusy && <p>Looking through the feedback…</p>}
            {open.error && (
              <div className="space-y-4">
                <ProblemNote text={problemText(open.error)} />
                <Button look="quiet" onClick={() => ask(open.question)}>
                  Try again
                </Button>
              </div>
            )}
          </Turn>
        )}
      </ol>
      <QuestionForm isBusy={isBusy} onAsk={ask} />
    </div>
  );
}

function Examples({ onChoose }: { onChoose: (question: string) => void }) {
  return (
    <section className="mt-8">
      <h2 className="font-bold">For example</h2>
      <ul className="mt-2 space-y-1">
        {EXAMPLES.map((question) => (
          <li key={question}>
            <button
              onClick={() => onChoose(question)}
              className="-mx-2 rounded-md px-2 py-2 text-left text-xl underline underline-offset-4 hover:bg-muted/30"
            >
              {question}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

type TurnProps = { question: string; children: ReactNode; ref: (item: HTMLElement | null) => void };

function Turn({ question, children, ref }: TurnProps) {
  return (
    <li ref={ref} className="scroll-mt-4">
      <h2 className="rounded-lg bg-secondary px-4 py-3 text-secondary-foreground text-xl font-bold break-words">
        {question}
      </h2>
      <div className="mt-5 sm:px-4">{children}</div>
    </li>
  );
}

function QuestionForm({ isBusy, onAsk }: { isBusy: boolean; onAsk: (question: string) => void }) {
  const [text, setText] = useState("");

  function send(event: FormEvent) {
    event.preventDefault();
    const question = text.trim();
    if (!question || isBusy) return;
    onAsk(question);
    setText("");
  }

  return (
    <form
      onSubmit={send}
      className="sticky bottom-0 mt-10 flex items-end gap-3 border-t bg-background py-4"
    >
      <div className="grow">
        <Field
          label="Your question"
          value={text}
          onChange={setText}
          autoComplete="off"
          maxLength={LONGEST_QUESTION}
        />
      </div>
      <Button busy={isBusy}>Ask</Button>
    </form>
  );
}

/** Scrolls to the newest question when it is asked, and again when its answer is there. But not
 *  when somebody only comes back to this page. */
function useNewestInView(moment: string): (item: HTMLElement | null) => void {
  const seen = useRef(moment);
  const newest = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (moment !== seen.current) newest.current?.scrollIntoView({ block: "start" });
    seen.current = moment;
  }, [moment]);
  return (item) => {
    if (item) newest.current = item; // the last item of the list is the last one to call this
  };
}

"use client";

import { useMutation } from "@tanstack/react-query";
import { createContext, useContext, useState, type ReactNode } from "react";
import { askAssistant, type Answer } from "./api";

type Conversation = {
  /** Every question that has an answer, the oldest first. */
  turns: { question: string; answer: Answer }[];
  /** The question that has no answer yet. With an error, it will not get one by itself. */
  open: { question: string; error: Error | null } | null;
  ask: (question: string) => void;
  startNew: () => void;
};

const ConversationContext = createContext<Conversation | null>(null);

/** It lives as long as the dashboard is open. After the logout or a reload, it is gone. */
export function ConversationProvider({ children }: { children: ReactNode }) {
  // Our API finds the earlier questions with this ID. So "and last month?" works.
  const [id, setId] = useState("");
  const [turns, setTurns] = useState<Conversation["turns"]>([]);
  const asking = useMutation({
    mutationFn: askAssistant,
    onSuccess: (answer, { question }) => setTurns((old) => [...old, { question, answer }]),
  });

  function ask(question: string) {
    const conversation_id = id || crypto.randomUUID();
    setId(conversation_id);
    asking.mutate({ question, conversation_id });
  }

  function startNew() {
    setId("");
    setTurns([]);
    asking.reset();
  }

  const open =
    asking.isPending || asking.isError
      ? { question: asking.variables.question, error: asking.error }
      : null;
  return (
    <ConversationContext value={{ turns, open, ask, startNew }}>{children}</ConversationContext>
  );
}

export function useConversation(): Conversation {
  const conversation = useContext(ConversationContext);
  if (!conversation) throw new Error("useConversation needs a ConversationProvider around it");
  return conversation;
}

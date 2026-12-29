"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { problemText } from "@/lib/api/problems";
import { Button, Field, ProblemNote } from "@/lib/ui";
import { addManager, getManagers, removeManager } from "./api";
import { RemoveRow } from "./RemoveRow";
import { Section } from "./Section";

export function Managers() {
  const queries = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const managers = useQuery({ queryKey: ["managers"], queryFn: getManagers });
  const adding = useMutation({
    mutationFn: addManager,
    onSuccess: () => {
      setEmail("");
      setPassword("");
      return queries.invalidateQueries({ queryKey: ["managers"] });
    },
  });
  const problem = adding.error ?? managers.error;

  function submit(event: FormEvent) {
    event.preventDefault();
    adding.mutate({ email, password });
  }

  return (
    <Section
      title="Managers"
      about="They can see all feedback, correct it and change the menu words. They can't add tablets or people."
    >
      {managers.data?.length === 0 && <p>No managers yet.</p>}
      <ul>
        {managers.data?.map((manager) => (
          <RemoveRow
            key={manager.id}
            name={manager.email}
            warning="They are logged out at once and can't log in again."
            remove={() => removeManager(manager.id)}
            list="managers"
          >
            <p className="font-semibold break-all">{manager.email}</p>
          </RemoveRow>
        ))}
      </ul>
      <form onSubmit={submit} className="space-y-4">
        <Field
          label="Email of the new manager"
          type="email"
          value={email}
          onChange={setEmail}
          autoComplete="off"
        />
        {/* The owner has to read it to pass it on, so it is not hidden. */}
        <Field
          label="First password"
          value={password}
          onChange={setPassword}
          autoComplete="off"
          minLength={10}
          maxLength={200}
          hint="At least 10 characters. We don't send an email, so tell them yourself. They can change it on this page."
        />
        <ProblemNote text={problem ? problemText(problem) : ""} />
        <Button busy={adding.isPending}>Add manager</Button>
      </form>
    </Section>
  );
}

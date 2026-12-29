"use client";

import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { problemText } from "@/lib/api/problems";
import { Button, Field, ProblemNote } from "@/lib/ui";
import { changePassword } from "./api";
import { Section } from "./Section";

export function OwnPassword({ email }: { email: string }) {
  const [old, setOld] = useState("");
  const [fresh, setFresh] = useState("");
  const changing = useMutation({
    mutationFn: changePassword,
    onSuccess: () => {
      setOld("");
      setFresh("");
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    changing.mutate({ old_password: old, new_password: fresh });
  }

  return (
    <Section title="Your password" about={`You are logged in as ${email}.`}>
      <form onSubmit={submit} className="space-y-4">
        <Field
          label="Old password"
          type="password"
          value={old}
          onChange={setOld}
          autoComplete="current-password"
        />
        <Field
          label="New password"
          type="password"
          value={fresh}
          onChange={setFresh}
          autoComplete="new-password"
          minLength={10}
          maxLength={200}
          hint="At least 10 characters."
        />
        <ProblemNote text={changing.error ? problemText(changing.error) : ""} />
        <Button busy={changing.isPending}>Change password</Button>
        <p role="status">
          {changing.isSuccess && "Changed. Everyone else who used your old password is logged out."}
        </p>
      </form>
    </Section>
  );
}

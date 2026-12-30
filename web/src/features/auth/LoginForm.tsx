"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { problemText } from "@/lib/api/problems";
import { Button, Field, ProblemNote } from "@/lib/ui";
import { logIn } from "./api";

export function LoginForm() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      await logIn(email, password);
      router.replace("/dashboard");
    } catch (error) {
      setProblem(problemText(error));
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-dvh place-items-center p-6">
      <form onSubmit={submit} className="w-full max-w-md space-y-5 rounded-xl border bg-card p-6 text-card-foreground shadow-md sm:p-8">
        <h1 className="text-3xl leading-tight font-bold">Log in to DineVoice</h1>
        <Field
          label="Email"
          type="email"
          value={email}
          onChange={setEmail}
          autoComplete="username"
          autoFocus
        />
        <Field
          label="Password"
          type="password"
          value={password}
          onChange={setPassword}
          autoComplete="current-password"
        />
        <ProblemNote text={problem} />
        <Button busy={busy}>{busy ? "Logging in…" : "Log in"}</Button>
        <p>
          Is this a tablet for customers?{" "}
          <Link href="/pair" className="font-semibold underline underline-offset-4">
            Connect it with a code
          </Link>
        </p>
      </form>
    </main>
  );
}

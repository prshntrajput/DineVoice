"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ApiError } from "@/lib/api/client";
import { pairTablet } from "./api";

const PROBLEMS: Record<string, string> = {
  wrong_code: "This code is wrong or too old. Ask the owner for a new one.",
  rate_limited: "Too many tries. Wait one minute, then type the code again.",
  offline: "No connection. Check the Wi-Fi, then try again.",
};

export function PairForm() {
  const router = useRouter();
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function connect(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      await pairTablet(code);
      router.replace("/record");
    } catch (error) {
      const code = error instanceof ApiError ? error.code : "unknown";
      setProblem(PROBLEMS[code] ?? "That did not work. Try again in a moment.");
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-dvh place-items-center bg-primary p-6 text-primary-foreground [--ring:currentColor]">
      <form onSubmit={connect} className="w-full max-w-md">
        <h1 className="text-4xl leading-tight font-bold">Connect this tablet</h1>
        <p className="mt-3 text-lg">
          The owner adds a tablet in the settings and gets a code. Type it here.
        </p>
        <label htmlFor="code" className="mt-8 block text-lg font-semibold">
          Code
        </label>
        <input
          id="code"
          value={code}
          onChange={(event) => setCode(event.target.value.toUpperCase())}
          placeholder="ABCD-2345"
          maxLength={9}
          required
          autoFocus
          autoComplete="off"
          autoCapitalize="characters"
          spellCheck={false}
          aria-describedby="problem"
          className="mt-2 w-full rounded-md bg-card px-4 py-3 text-3xl font-semibold tracking-widest text-card-foreground placeholder:text-muted-foreground"
        />
        <p id="problem" role="alert" className="my-3 min-h-14 text-lg">
          {problem}
        </p>
        <button
          disabled={busy}
          className="w-full rounded-lg bg-primary-foreground py-4 text-xl font-bold text-primary disabled:opacity-60"
        >
          {busy ? "Connecting…" : "Connect tablet"}
        </button>
      </form>
    </main>
  );
}

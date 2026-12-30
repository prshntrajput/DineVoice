"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/api/client";
import { getSavedTablet, getThisTablet, type Tablet } from "@/features/tablet/api";
import { emptyOutbox, putInOutbox } from "./outbox";
import { startRecorder, type Recorder, type Recording } from "./recorder";
import { Check, Done, Notice, Problem, RecordingNow, Start, type ProblemKind } from "./steps";

const MIN_SECONDS = 1;
const WALKED_AWAY_MS = 60_000;
const THANKS_MS = 5_000;
const TRY_AGAIN_MS = 30_000;

type Step =
  | { name: "start" }
  | { name: "notice" }
  | { name: "recording"; recorder: Recorder }
  | { name: "check"; recording: Recording }
  | { name: "done" }
  | { name: "problem"; kind: ProblemKind };

// The whole screen changes its colour, so the staff can see from far away what a tablet is doing.
const CALM =
  "bg-primary text-primary-foreground [--main:var(--primary-foreground)] [--on-main:var(--primary)] [--ring:currentColor]";
const LISTENING = "bg-destructive text-destructive-foreground [--ring:currentColor]";
const CHECKING =
  "bg-secondary text-secondary-foreground [--main:var(--primary)] [--on-main:var(--primary-foreground)] [--ring:currentColor]";
const COLORS: Record<Step["name"], string> = {
  start: CALM,
  notice: CALM,
  recording: LISTENING,
  check: CHECKING,
  done: CALM,
  problem: CALM,
};

/** Finds out who this tablet is, then shows the steps for the customer. */
export function RecordingScreen() {
  const [tablet, setTablet] = useState<Tablet | "loading" | StaffProblem>("loading");

  const load = useCallback(async () => {
    try {
      setTablet(await getThisTablet());
    } catch (error) {
      const status = error instanceof ApiError ? error.status : 0;
      if (status === 401) setTablet("not_paired");
      else setTablet(getSavedTablet() ?? (status === 0 ? "offline" : "server_down"));
    }
  }, []);

  useEffect(() => {
    // The first answer comes later, so this does not draw the screen twice at once.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  if (tablet === "loading") return <main className="min-h-dvh bg-primary" aria-busy="true" />;
  if (typeof tablet === "string") return <ForStaff problem={tablet} onRetry={load} />;
  return <CustomerSteps tablet={tablet} onNextCustomer={load} />;
}

function CustomerSteps({ tablet, onNextCustomer }: { tablet: Tablet; onNextCustomer: () => void }) {
  const [step, setStep] = useState<Step>({ name: "start" });
  // Some tablets need seconds to open the microphone. The button shows that the tap was seen.
  const [opening, setOpening] = useState(false);
  const customer = useRef(0);
  const goToStart = useCallback(() => {
    customer.current += 1;
    setOpening(false);
    setStep({ name: "start" });
  }, []);

  useOutbox(tablet.restaurant_id);
  useWalkedAway(step, goToStart);
  useStopWhenHidden(step, goToStart);

  useEffect(() => {
    if (step.name !== "done") return;
    const timer = setTimeout(() => {
      goToStart();
      onNextCustomer(); // was this tablet removed meanwhile?
    }, THANKS_MS);
    return () => clearTimeout(timer);
  }, [step, goToStart, onNextCustomer]);

  async function record() {
    const thisCustomer = customer.current;
    const stillHere = () => customer.current === thisCustomer;
    setOpening(true);
    try {
      const recorder = await startRecorder((recording) => {
        const tooShort = recording.seconds < MIN_SECONDS || recording.audio.size === 0;
        setStep(tooShort ? { name: "problem", kind: "too_short" } : { name: "check", recording });
      });
      // The browser may ask "Allow the microphone?" for a long time, until this person has left.
      if (stillHere()) setStep({ name: "recording", recorder });
      else recorder.cancel();
    } catch (error) {
      if (!stillHere()) return;
      const blocked = error instanceof DOMException && error.name === "NotAllowedError";
      setStep({ name: "problem", kind: blocked ? "blocked" : "no_microphone" });
    } finally {
      if (stillHere()) setOpening(false);
    }
  }

  async function send(recording: Recording) {
    try {
      await putInOutbox(recording, tablet.restaurant_id);
    } catch {
      setStep({ name: "problem", kind: "not_saved" });
      return;
    }
    // From here on it is safe, even without internet. So the customer does not have to wait.
    setStep({ name: "done" });
    void emptyOutbox(tablet.restaurant_id).catch(() => undefined); // useOutbox tries again
  }

  return (
    <main
      className={`flex min-h-dvh flex-col gap-4 p-[clamp(1.25rem,4vmin,3rem)] transition-colors duration-300 select-none motion-reduce:transition-none ${COLORS[step.name]}`}
    >
      <p className="text-xl font-bold">{tablet.restaurant}</p>
      <div className="grid flex-1 items-center gap-8 landscape:grid-cols-[1fr_auto] landscape:gap-12">
        {step.name === "start" && <Start onTap={() => setStep({ name: "notice" })} />}
        {step.name === "notice" && (
          <Notice
            restaurant={tablet.restaurant}
            opening={opening}
            onAgree={record}
            onRefuse={goToStart}
          />
        )}
        {step.name === "recording" && <RecordingNow recorder={step.recorder} />}
        {step.name === "check" && (
          <Check
            recording={step.recording}
            onSend={() => send(step.recording)}
            onAgain={record}
          />
        )}
        {step.name === "done" && <Done />}
        {step.name === "problem" && <Problem kind={step.kind} onRetry={record} onBack={goToStart} />}
      </div>
    </main>
  );
}

/** Sends what waits: now, when the internet comes back, and every 30 seconds. */
function useOutbox(restaurantId: string) {
  useEffect(() => {
    const tryNow = () => void emptyOutbox(restaurantId).catch(() => undefined);
    tryNow();
    const timer = setInterval(tryNow, TRY_AGAIN_MS);
    window.addEventListener("online", tryNow);
    return () => {
      clearInterval(timer);
      window.removeEventListener("online", tryNow);
    };
  }, [restaurantId]);
}

/** The next customer must never hear the last customer's voice. */
function useWalkedAway(step: Step, goToStart: () => void) {
  useEffect(() => {
    if (step.name === "start" || step.name === "recording" || step.name === "done") return;
    let timer = setTimeout(goToStart, WALKED_AWAY_MS);
    const stillHere = () => {
      clearTimeout(timer);
      timer = setTimeout(goToStart, WALKED_AWAY_MS);
    };
    window.addEventListener("pointerdown", stillHere);
    window.addEventListener("keydown", stillHere);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("pointerdown", stillHere);
      window.removeEventListener("keydown", stillHere);
    };
  }, [step, goToStart]);
}

/** Someone locked the tablet or opened another app. Then the browser mutes the microphone. */
function useStopWhenHidden(step: Step, goToStart: () => void) {
  const recorder = step.name === "recording" ? step.recorder : null;
  useEffect(() => {
    if (!recorder) return;
    const onChange = () => {
      if (document.hidden) {
        recorder.cancel();
        goToStart();
      }
    };
    document.addEventListener("visibilitychange", onChange);
    return () => {
      document.removeEventListener("visibilitychange", onChange);
      recorder.cancel(); // only has an effect if this page is left while recording
    };
  }, [recorder, goToStart]);
}

const STAFF_PROBLEMS = {
  not_paired: {
    title: "This tablet is not connected",
    help: "The owner can add it in the settings and gets a code for it.",
  },
  offline: {
    title: "No connection",
    help: "Check the Wi-Fi of this tablet, then try again.",
  },
  server_down: {
    title: "Our server does not answer",
    help: "The Wi-Fi of this tablet works. Wait a moment, then try again.",
  },
};

type StaffProblem = keyof typeof STAFF_PROBLEMS;

function ForStaff({ problem, onRetry }: { problem: StaffProblem; onRetry: () => void }) {
  const { title, help } = STAFF_PROBLEMS[problem];
  const look =
    "mt-8 block w-full rounded-lg bg-primary-foreground py-4 text-center text-xl font-bold text-primary";
  return (
    <main className="grid min-h-dvh place-items-center bg-primary p-6 text-primary-foreground [--ring:currentColor]">
      <div className="w-full max-w-md">
        <h1 className="text-4xl leading-tight font-bold">{title}</h1>
        <p className="mt-3 text-lg">{help}</p>
        {problem === "not_paired" ? (
          <Link href="/pair" className={look}>
            Type the code
          </Link>
        ) : (
          <button onClick={onRetry} className={look}>
            Try again
          </button>
        )}
      </div>
    </main>
  );
}

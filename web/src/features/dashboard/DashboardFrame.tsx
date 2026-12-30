"use client";

import {
  MutationCache,
  QueryCache,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { ConversationProvider } from "@/features/assistant/Conversation";
import { logOut } from "@/features/auth/api";
import { useMe } from "@/features/auth/useMe";
import { useWaitingCount } from "@/features/review/api";
import { ApiError } from "@/lib/api/client";
import { problemText } from "@/lib/api/problems";
import { Button, ProblemNote } from "@/lib/ui";

const HOME = "/dashboard";
const PAGES = [
  { href: HOME, name: "Home" },
  { href: "/dashboard/ask", name: "Ask" },
  { href: "/dashboard/feedback", name: "Feedback" },
  { href: "/dashboard/review", name: "Review" },
  { href: "/dashboard/reports", name: "Reports" },
  { href: "/dashboard/settings", name: "Settings" },
];

/** Everything inside can load data. When the login has ended, any answer leads to the login. */
export function DashboardFrame({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [client] = useState(() => {
    const onError = (error: unknown) => {
      if (isStatus(error, 401)) router.replace("/login");
    };
    return new QueryClient({
      queryCache: new QueryCache({ onError }), // loading something
      mutationCache: new MutationCache({ onError }), // changing something
      defaultOptions: {
        // Asking again helps when the internet is bad, but not when the API says no.
        queries: { retry: (tries, error) => tries < 2 && !isRefusal(error) },
      },
    });
  });
  return (
    <QueryClientProvider client={client}>
      {/* Outside of the pages, so the conversation is still there after a look at the proof. */}
      <ConversationProvider>
        <Frame>{children}</Frame>
      </ConversationProvider>
    </QueryClientProvider>
  );
}

function Frame({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const me = useMe();
  const waiting = useWaitingCount().data ?? "0";
  const [problem, setProblem] = useState("");

  async function leave() {
    try {
      await logOut();
    } catch (error) {
      // Without an answer the login still works, so we must not act as if it had ended.
      if (!isStatus(error, 401)) return setProblem(`You are still logged in. ${problemText(error)}`);
    }
    router.replace("/login"); // this page goes away, and all loaded feedback with it
  }

  if (!me.data) {
    const waiting = me.isPending || isStatus(me.error, 401);
    return (
      <main className="grid min-h-dvh place-items-center bg-white p-6 text-ink" aria-busy={waiting}>
        {!waiting && (
          <div className="space-y-4 text-center">
            <p className="text-xl">{problemText(me.error)}</p>
            <Button onClick={() => void me.refetch()}>Try again</Button>
          </div>
        )}
      </main>
    );
  }
  return (
    <div className="min-h-dvh bg-white text-lg text-ink">
      <header className="bg-leaf text-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-baseline gap-x-8 gap-y-2 px-5 py-3">
          <p className="text-xl font-bold">{me.data.restaurant}</p>
          {/* On a phone, the pages get a row of their own. */}
          <nav className="order-last flex w-full flex-wrap gap-x-3 text-base sm:order-none sm:w-auto sm:gap-x-6 sm:text-lg">
            {PAGES.map(({ href, name }) => (
              <Link
                key={href}
                href={href}
                aria-current={isOpen(href, path) ? "page" : undefined}
                className="border-b-4 border-transparent py-1 aria-[current=page]:border-haldi aria-[current=page]:font-bold"
              >
                {name}
                {name === "Review" && waiting !== "0" && ` (${waiting})`}
              </Link>
            ))}
          </nav>
          <button onClick={leave} className="ml-auto underline underline-offset-4">
            Log out
          </button>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-5 py-8">
        <ProblemNote text={problem} />
        {children}
      </main>
    </div>
  );
}

/** All addresses start with the one of the home page, so that one must fit exactly. */
function isOpen(href: string, path: string): boolean {
  return href === HOME ? path === HOME : path.startsWith(href);
}

function isStatus(error: unknown, status: number): boolean {
  return error instanceof ApiError && error.status === status;
}

function isRefusal(error: unknown): boolean {
  return error instanceof ApiError && error.status >= 400 && error.status < 500;
}

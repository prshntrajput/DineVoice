import type { ReactNode } from "react";

type Props = { title: string; about: string; children: ReactNode };

/** What it is on the left, and what you can do on the right. */
export function Section({ title, about, children }: Props) {
  return (
    <section className="grid gap-x-10 gap-y-4 border-t-2 border-ink py-8 lg:grid-cols-[1fr_2fr]">
      <div>
        <h2 className="text-2xl font-bold">{title}</h2>
        <p className="mt-2 max-w-[45ch]">{about}</p>
      </div>
      <div className="max-w-xl space-y-5">{children}</div>
    </section>
  );
}

import Link from "next/link";
import type { Sentiment } from "@/features/feedback/api";

const COLORS: Record<Sentiment, { bar: string; rest: string }> = {
  negative: { bar: "bg-destructive", rest: "bg-destructive/15" },
  positive: { bar: "bg-accent", rest: "bg-accent/20" },
  neutral: { bar: "bg-chart-1", rest: "bg-chart-1/15" },
};

type Props = {
  name: string;
  /** The list with exactly these customers. */
  href: string;
  part: number;
  whole: number;
  sentiment: Sentiment | null;
  note?: string;
};

/** How many of all customers talked about one thing. */
export function ShareBar({ name, href, part, whole, sentiment, note }: Props) {
  const { bar, rest } = COLORS[sentiment ?? "neutral"];
  return (
    <Link href={href} className="-mx-2 block rounded-md px-2 py-2 hover:bg-muted/30">
      <span className="flex items-baseline justify-between gap-4">
        <span className="font-semibold break-words">{name}</span>
        <span className="shrink-0">
          {part} of {whole}
        </span>
      </span>
      {/* The full length is all customers. So a short bar really is a small problem. */}
      <span className={`mt-1 block h-3 rounded-sm ${rest}`}>
        <span
          className={`block h-3 rounded-sm ${bar}`}
          style={{ width: `${(100 * part) / whole}%` }}
        />
      </span>
      {note && <span className="mt-1 block text-base">{note}</span>}
    </Link>
  );
}

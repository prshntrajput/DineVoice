import Link from "next/link";

type Quote = { feedback_id: string; evidence: string; observation: string };

/** The customers' own words. A click opens the whole feedback with its recording. */
export function Quotes({ quotes }: { quotes: Quote[] }) {
  return (
    <ul className="mt-3 space-y-2 border-l-4 border-primary pl-4">
      {quotes.map(({ feedback_id, evidence, observation }) => (
        <li key={feedback_id + evidence}>
          <Link href={`/dashboard/feedback/${feedback_id}`} className="block hover:bg-muted/30">
            <span className="underline decoration-muted-foreground underline-offset-4">“{evidence}”</span>
            <span className="block text-base">{observation}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

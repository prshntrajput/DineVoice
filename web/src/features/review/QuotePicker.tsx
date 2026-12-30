import { isInside, type Range, type Token } from "./words";

type Props = {
  tokens: Token[];
  /** What the manager is choosing now. */
  chosen: Range | null;
  /** The quotes of the points that are ready. */
  used: Range[];
  onTap: (place: number) => void;
};

/** The transcript, and every word in it can be tapped. */
export function QuotePicker({ tokens, chosen, used, onTap }: Props) {
  return (
    <div
      role="group"
      aria-label="The customer's words"
      className="mt-3 max-w-[60ch] text-2xl leading-loose whitespace-pre-line"
    >
      {tokens.map((token, place) => {
        const isChosen = chosen !== null && isInside(place, chosen);
        const isUsed = used.some((range) => isInside(place, range));
        const color = isChosen ? "bg-primary/45" : isUsed ? "bg-primary/20" : "";
        // With the line height of Montserrat, words and spaces are equally high. So the mark has no
        // gaps, also between English and Hindi words.
        if (!token.isWord) {
          return (
            <span key={place} className={color}>
              {token.text}
            </span>
          );
        }
        return (
          <button
            key={place}
            type="button"
            aria-pressed={isChosen}
            onClick={() => onTap(place)}
            className={`cursor-pointer leading-[1.219] ${color || "rounded-sm hover:bg-muted/50"}`}
          >
            {token.text}
          </button>
        );
      })}
    </div>
  );
}

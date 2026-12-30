/** The same sentence in both languages. Hindi has its own "lang", so screen readers say it right. */
export type Words = { hi: string; en: string };

export function Both({ words, className = "" }: { words: Words; className?: string }) {
  return (
    <span className={`block ${className}`}>
      <span lang="hi" className="block">
        {words.hi}
      </span>
      <span className="block">{words.en}</span>
    </span>
  );
}

export function Headline({ words }: { words: Words }) {
  return (
    <h1 className="text-[clamp(1.9rem,5.2vmax,4rem)] leading-[1.12] font-bold text-balance">
      <Both words={words} className="space-y-[0.15em]" />
    </h1>
  );
}

type BigButtonProps = { words: Words; onTap: () => void; main?: boolean; busy?: boolean };

export function BigButton({ words, onTap, main = false, busy = false }: BigButtonProps) {
  // Each step sets the two colours of its main button, so it is easy to see on every background.
  const look = main ? "bg-(--main) text-(--on-main)" : "border-3 border-current";
  return (
    <button
      type="button"
      onClick={onTap}
      disabled={busy}
      className={`min-w-36 touch-manipulation disabled:opacity-60 rounded-lg px-4 py-3 text-lg sm:min-w-40 sm:px-8 sm:text-xl leading-snug font-bold ${look}`}
    >
      <Both words={words} />
    </button>
  );
}

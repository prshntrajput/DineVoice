import type { ReactNode, Ref } from "react";
import { BOWLS } from "./recorder";

const RIM = 184;
const RIM_LENGTH = 2 * Math.PI * RIM;
// A picture of a steel plate with food. It looks the same in light and dark mode.
const STEEL = "#e4e4e7";
const DARK_STEEL = "#b0b0b8";
const INK = "#333333";
const BOWL_COLORS = ["#f5b70a", "#3f8f3a", "#d6336c", "#e2571e", "#8a5a2b"];

type PlateProps = {
  label: string;
  icon: "speak" | "stop" | "play" | "pause" | "none";
  /** How much of the rim is filled, from 0 to 1. */
  filled?: number;
  /** An eaten plate has empty bowls. */
  empty?: boolean;
  /** The recording changes the size of the food many times a second, without React. */
  foodRef?: Ref<SVGGElement>;
  onTap?: () => void;
};

/** A thali seen from above. It is the one big button of every step. */
export function Plate({ label, icon, filled = 0, empty = false, foodRef, onTap }: PlateProps) {
  const drawing = (
    <svg viewBox="0 0 400 400" aria-hidden="true" className="block size-full">
      <circle cx="200" cy="200" r="198" fill={STEEL} />
      <circle cx="200" cy="200" r={RIM} fill="none" strokeWidth="10" stroke={DARK_STEEL} />
      <circle
        cx="200"
        cy="200"
        r={RIM}
        fill="none"
        strokeWidth="10"
        stroke={INK}
        strokeDasharray={`${filled * RIM_LENGTH} ${RIM_LENGTH}`}
        transform="rotate(-90 200 200)"
      />
      <g ref={foodRef}>
        {Array.from({ length: BOWLS }, (_, bowl) => (
          <Bowl key={bowl} number={bowl} empty={empty} />
        ))}
      </g>
      <circle cx="200" cy="200" r="74" fill={empty ? DARK_STEEL : "white"} />
      <g fill={INK}>{ICONS[icon]}</g>
    </svg>
  );
  const size = "aspect-square w-[min(78vw,56dvh)] landscape:w-[min(44vw,82dvh)]";
  if (!onTap) return <div className={size}>{drawing}</div>;
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onTap}
      className={`${size} touch-manipulation rounded-full transition-transform active:scale-[0.97]`}
    >
      {drawing}
    </button>
  );
}

function Bowl({ number, empty }: { number: number; empty: boolean }) {
  const angle = (number / BOWLS) * 2 * Math.PI - Math.PI / 2;
  const x = 200 + 122 * Math.cos(angle);
  const y = 200 + 122 * Math.sin(angle);
  return (
    <g transform={`translate(${x.toFixed(2)} ${y.toFixed(2)})`}>
      <circle r="40" fill={DARK_STEEL} />
      {!empty && <circle r="33" fill={BOWL_COLORS[number]} data-food />}
    </g>
  );
}

const ICONS: Record<PlateProps["icon"], ReactNode> = {
  speak: (
    <g>
      <rect x="185" y="156" width="30" height="54" rx="15" />
      <path
        d="M172 194v3a28 28 0 0 0 56 0v-3M200 225v18M182 243h36"
        fill="none"
        stroke={INK}
        strokeWidth="8"
        strokeLinecap="round"
      />
    </g>
  ),
  stop: <rect x="174" y="174" width="52" height="52" rx="6" />,
  play: <path d="M182 166v68l56-34z" />,
  pause: <path d="M176 170h16v60h-16zM208 170h16v60h-16z" />,
  none: null,
};

"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type BarShapeProps,
  type TooltipContentProps,
} from "recharts";
import type { Sentiment } from "@/features/feedback/api";
import { showDay } from "./numbers";

type Day = { day: string; feedbacks: number; matching: number };
type Column = Day & { without: number };

const COLORS: Record<Sentiment, { key: string; column: string }> = {
  negative: { key: "bg-beet", column: "var(--color-beet)" },
  positive: { key: "bg-leaf", column: "var(--color-leaf)" },
  neutral: { key: "bg-ink", column: "var(--color-ink)" },
};

const GAP = 2;
const ROUND = 4;

type Props = {
  days: Day[];
  /** What the coloured part of each column is, like "With a complaint". */
  name: string;
  sentiment: Sentiment | null;
};

/** One column for each day. The coloured part stands on the ground, so it is easy to compare. */
export function DaysChart({ days, name, sentiment }: Props) {
  const colors = COLORS[sentiment ?? "neutral"];
  const columns: Column[] = days.map((day) => ({
    ...day,
    without: day.feedbacks - day.matching,
  }));
  const hasOthers = columns.some(({ without }) => without > 0);
  return (
    <figure>
      <figcaption className="flex flex-wrap gap-x-6 gap-y-1">
        <Key color={colors.key} text={name} />
        {hasOthers && <Key color="bg-steel-dark" text="All others" />}
      </figcaption>
      <div className="mt-3 h-64">
        <ResponsiveContainer>
          <BarChart data={columns} maxBarSize={24} barCategoryGap="15%" margin={{ top: 8 }}>
            <CartesianGrid vertical={false} stroke="var(--color-steel)" />
            <XAxis
              dataKey="day"
              tickFormatter={(day: string) => showDay(day)}
              tickLine={false}
              minTickGap={24}
              stroke="var(--color-steel-dark)"
              tick={{ fill: "var(--color-ink)", fontSize: 14 }}
            />
            <YAxis
              allowDecimals={false}
              width={32}
              axisLine={false}
              tickLine={false}
              tick={{ fill: "var(--color-ink)", fontSize: 14 }}
            />
            <Tooltip
              content={(note) => <DayNote {...note} name={name} />}
              isAnimationActive={false}
              cursor={{ fill: "var(--color-steel)", opacity: 0.5 }}
            />
            <Bar
              dataKey="matching"
              stackId="day"
              fill={colors.column}
              shape={Lower}
              isAnimationActive={false}
            />
            <Bar
              dataKey="without"
              stackId="day"
              fill="var(--color-steel-dark)"
              shape={Upper}
              isAnimationActive={false}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="mt-3">
        <summary className="cursor-pointer underline underline-offset-4">Show as a table</summary>
        <table className="mt-3 tabular-nums">
          <thead>
            <tr className="border-b-2 border-ink text-left">
              <th className="py-1 pr-8">Day</th>
              <th className="py-1 pr-8">Feedback</th>
              <th className="py-1">{name}</th>
            </tr>
          </thead>
          <tbody>
            {days.toReversed().map(({ day, feedbacks, matching }) => (
              <tr key={day} className="border-b border-steel">
                <td className="py-1 pr-8">{showDay(day)}</td>
                <td className="py-1 pr-8">{feedbacks}</td>
                <td className="py-1">{matching}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

function Key({ color, text }: { color: string; text: string }) {
  return (
    <span className="flex items-center gap-2">
      <span className={`size-3 rounded-sm ${color}`} />
      {text}
    </span>
  );
}

function Lower(props: BarShapeProps) {
  const { without } = props.payload as Column;
  return <Part {...props} isTop={without === 0} gap={0} />;
}

function Upper(props: BarShapeProps) {
  const { matching } = props.payload as Column;
  return <Part {...props} isTop gap={matching ? GAP : 0} />;
}

/** A part of a column. Only the top of the column is round, and white air separates the parts. */
function Part(props: BarShapeProps & { isTop: boolean; gap: number }) {
  const { x, y, width, fill, isTop, gap } = props;
  const height = props.height - gap;
  if (height <= 0) return null;
  const r = isTop ? Math.min(ROUND, width / 2, height) : 0;
  const path = `M${x},${y + height} v${r - height} q0,${-r} ${r},${-r} h${width - 2 * r} q${r},0 ${r},${r} v${height - r} z`;
  return <path d={path} fill={fill} />;
}

function DayNote({ active, payload, name }: TooltipContentProps & { name: string }) {
  if (!active || !payload?.length) return null;
  const { day, feedbacks, matching } = payload[0].payload as Column;
  return (
    <div className="rounded-md border-2 border-ink bg-white px-3 py-2">
      <p className="font-semibold">{showDay(day, "long")}</p>
      <p>
        {feedbacks === 0 ? "No feedback" : `${name}: ${matching} of ${feedbacks}`}
      </p>
    </div>
  );
}

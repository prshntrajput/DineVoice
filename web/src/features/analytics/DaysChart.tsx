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
import type { TrendDay } from "./api";
import { showDay } from "./numbers";

type Column = TrendDay & { without: number };

const GAP = 2;
const ROUND = 4;

/** One column for each day. The red part stands on the ground, so its height is easy to compare. */
export function DaysChart({ days }: { days: TrendDay[] }) {
  const columns: Column[] = days.map((day) => ({
    ...day,
    without: day.feedbacks - day.with_complaint,
  }));
  return (
    <figure>
      <figcaption className="flex flex-wrap gap-x-6 gap-y-1">
        <Key color="bg-beet" text="With a complaint" />
        <Key color="bg-steel-dark" text="Without" />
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
              content={DayNote}
              isAnimationActive={false}
              cursor={{ fill: "var(--color-steel)", opacity: 0.5 }}
            />
            <Bar
              dataKey="with_complaint"
              stackId="day"
              fill="var(--color-beet)"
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
  const { with_complaint } = props.payload as Column;
  return <Part {...props} isTop gap={with_complaint ? GAP : 0} />;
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

function DayNote({ active, payload }: TooltipContentProps) {
  if (!active || !payload?.length) return null;
  const { day, feedbacks, with_complaint } = payload[0].payload as Column;
  return (
    <div className="rounded-md border-2 border-ink bg-white px-3 py-2">
      <p className="font-semibold">{showDay(day, "long")}</p>
      <p>
        {feedbacks === 0 ? "No feedback" : `${with_complaint} of ${feedbacks} had a complaint`}
      </p>
    </div>
  );
}

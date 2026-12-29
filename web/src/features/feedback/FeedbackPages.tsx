"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import Link from "next/link";
import type { ReactNode } from "react";
import { problemText } from "@/lib/api/problems";
import { Button, ProblemNote } from "@/lib/ui";
import { getFeedbackPage, type FeedbackInList, type Filters } from "./api";
import { PointTag } from "./PointTag";
import { useTimes } from "./times";
import { STATUSES } from "./words";

const LOOK_AGAIN_MS = 15_000;

/** All feedback that fits the filters, newest first. "empty" is shown when there is none. */
export function FeedbackPages({ filters, empty }: { filters: Filters; empty: ReactNode }) {
  const list = useInfiniteQuery({
    queryKey: ["feedback", "list", filters],
    queryFn: ({ pageParam }) => getFeedbackPage(filters, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
    refetchInterval: LOOK_AGAIN_MS, // new feedback appears without a reload
  });
  const items = list.data?.pages.flatMap((page) => page.items);

  return (
    <div aria-busy={list.isPending}>
      <ProblemNote text={list.error ? problemText(list.error) : ""} />
      {items?.length === 0 && empty}
      {items && <Days items={items} />}
      {list.hasNextPage && (
        <div className="mt-8">
          <Button
            look="quiet"
            busy={list.isFetchingNextPage}
            onClick={() => void list.fetchNextPage()}
          >
            Show older feedback
          </Button>
        </div>
      )}
    </div>
  );
}

function Days({ items }: { items: FeedbackInList[] }) {
  const { day, ready } = useTimes();
  if (!ready) return null;
  const days = new Map<string, FeedbackInList[]>();
  for (const item of items) {
    const name = day(item.created_at);
    days.set(name, [...(days.get(name) ?? []), item]);
  }
  return [...days].map(([name, ofThisDay]) => (
    <section key={name} className="mb-8">
      <h2 className="border-b-2 border-ink pb-1 text-xl font-bold">{name}</h2>
      <ul>
        {ofThisDay.map((item) => (
          <Item key={item.id} item={item} />
        ))}
      </ul>
    </section>
  ));
}

function Item({ item }: { item: FeedbackInList }) {
  const { time } = useTimes();
  return (
    <li className="border-b border-steel-dark">
      <Link
        href={`/dashboard/feedback/${item.id}`}
        className="grid gap-x-6 gap-y-2 py-4 hover:bg-steel/40 sm:grid-cols-[8rem_1fr]"
      >
        <span>
          <span className="block font-semibold tabular-nums">{time(item.created_at)}</span>
          <span className="block text-base">{item.tablet}</span>
        </span>
        <span className="block space-y-2">
          <span className="block max-w-[70ch]">{sentenceFor(item)}</span>
          <span className="flex flex-wrap gap-2">
            {item.points.map((point, place) => (
              <PointTag key={place} sentiment={point.sentiment} text={point.aspect} />
            ))}
          </span>
        </span>
      </Link>
    </li>
  );
}

function sentenceFor(item: FeedbackInList): string {
  if (item.status !== "done") return STATUSES[item.status];
  return item.summary || "This customer said nothing about the restaurant.";
}

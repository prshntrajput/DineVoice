"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { problemText } from "@/lib/api/problems";
import { Button, Field, ProblemNote, Select } from "@/lib/ui";
import { getFeedbackPage, type FeedbackInList, type Filters } from "./api";
import { PointTag } from "./PointTag";
import { useTimes } from "./times";
import { CATEGORIES, SENTIMENTS, STATUSES } from "./words";

const LOOK_AGAIN_MS = 15_000;

export function FeedbackList() {
  const [filters, setFilters] = useFilters();
  const list = useInfiniteQuery({
    queryKey: ["feedback", "list", filters],
    queryFn: ({ pageParam }) => getFeedbackPage(filters, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
    refetchInterval: LOOK_AGAIN_MS, // new feedback appears without a reload
  });
  const items = list.data?.pages.flatMap((page) => page.items);
  const filtered = Object.values(filters).some(Boolean);

  return (
    <>
      <h1 className="text-4xl font-bold">Feedback</h1>
      <div className="mt-5 grid grid-cols-2 gap-3 text-base lg:grid-cols-5">
        <Select
          label="Feeling"
          value={filters.sentiment}
          options={{ "": "All", ...SENTIMENTS }}
          onChange={(sentiment) => setFilters({ sentiment })}
        />
        <Select
          label="About"
          value={filters.category}
          options={{ "": "Everything", ...CATEGORIES }}
          onChange={(category) => setFilters({ category })}
        />
        <Select
          label="Status"
          value={filters.status}
          options={{ "": "All", ...STATUSES }}
          onChange={(status) => setFilters({ status })}
        />
        <Field
          label="From"
          type="date"
          required={false}
          value={filters.from_day}
          onChange={(from_day) => setFilters({ from_day })}
        />
        <Field
          label="To"
          type="date"
          required={false}
          value={filters.to_day}
          onChange={(to_day) => setFilters({ to_day })}
        />
      </div>

      <div className="mt-8" aria-busy={list.isPending}>
        <ProblemNote text={list.error ? problemText(list.error) : ""} />
        {items?.length === 0 &&
          (filtered ? (
            <div className="space-y-4">
              <p>No feedback fits these filters.</p>
              <Button look="quiet" onClick={() => setFilters(NO_FILTERS)}>
                Show all feedback
              </Button>
            </div>
          ) : (
            <p>No feedback yet. As soon as a customer speaks into a tablet, it appears here.</p>
          ))}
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
    </>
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

const NO_FILTERS: Filters = { status: "", category: "", sentiment: "", from_day: "", to_day: "" };

/** They live in the address. So "back" works, and an owner can save or send a link. */
function useFilters(): [Filters, (changes: Partial<Filters>) => void] {
  const address = useSearchParams();

  const allowed = <Value extends string>(name: keyof Filters, values: Record<Value, string>) => {
    const value = address.get(name) ?? "";
    return Object.hasOwn(values, value) ? (value as Value) : "";
  };
  const filters: Filters = {
    status: allowed("status", STATUSES),
    category: allowed("category", CATEGORIES),
    sentiment: allowed("sentiment", SENTIMENTS),
    from_day: address.get("from_day") ?? "",
    to_day: address.get("to_day") ?? "",
  };
  const change = (changes: Partial<Filters>) => {
    // We read the address again, because after two quick choices `filters` can still be old.
    const query = new URLSearchParams(window.location.search);
    for (const [name, value] of Object.entries(changes)) {
      if (value) query.set(name, value);
      else query.delete(name);
    }
    window.history.replaceState(null, "", `?${query}`); // Next.js notices this too
  };
  return [filters, change];
}

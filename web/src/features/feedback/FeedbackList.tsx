"use client";

import { useSearchParams } from "next/navigation";
import { Button, Field, Select } from "@/lib/ui";
import { NO_FILTERS, type Filters } from "./api";
import { FeedbackPages } from "./FeedbackPages";
import { CATEGORIES, SENTIMENTS, STATUSES } from "./words";

export function FeedbackList() {
  const [filters, setFilters] = useFilters();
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

      {filters.aspect && (
        <p className="mt-5">
          Only about <strong>{filters.aspect}</strong>.{" "}
          <button
            onClick={() => setFilters({ aspect: "" })}
            className="underline underline-offset-4"
          >
            Show all topics
          </button>
        </p>
      )}

      <div className="mt-8">
        <FeedbackPages
          filters={filters}
          empty={
            filtered ? (
              <div className="space-y-4">
                <p>No feedback fits these filters.</p>
                <Button look="quiet" onClick={() => setFilters(NO_FILTERS)}>
                  Show all feedback
                </Button>
              </div>
            ) : (
              <p>No feedback yet. As soon as a customer speaks into a tablet, it appears here.</p>
            )
          }
        />
      </div>
    </>
  );
}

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
    aspect: address.get("aspect") ?? "",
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

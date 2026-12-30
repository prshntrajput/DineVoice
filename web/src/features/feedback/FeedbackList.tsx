"use client";

import { useSearchParams } from "next/navigation";
import { Button, Field, Select } from "@/lib/ui";
import { NO_FILTERS, toQuery, type Category, type Filters } from "./api";
import { FeedbackPages } from "./FeedbackPages";
import { CATEGORIES, SENTIMENTS, STATUSES } from "./words";

export function FeedbackList() {
  const [filters, setFilters] = useFilters();
  const filtered = toQuery(filters).size > 0;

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
        <AreaSelect chosen={filters.category} onChange={(category) => setFilters({ category })} />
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

      {filters.aspect.length > 0 && (
        <p className="mt-5">
          Only about <strong>{filters.aspect.join(", ")}</strong>.{" "}
          <button
            onClick={() => setFilters({ aspect: [] })}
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

type AreaProps = { chosen: Category[]; onChange: (areas: Category[]) => void };

/** A person chooses one area. Only a link of the assistant can come with several. */
function AreaSelect({ chosen, onChange }: AreaProps) {
  const all = { "": "Everything", ...CATEGORIES };
  const choose = (area: Category | "") => onChange(area ? [area] : []);
  if (chosen.length > 1) {
    const names = chosen.map((area) => CATEGORIES[area]).join(", ");
    return (
      <Select
        label="About"
        value="several"
        options={{ ...all, several: names }}
        onChange={(area) => area !== "several" && choose(area)}
      />
    );
  }
  return <Select label="About" value={chosen[0] ?? ""} options={all} onChange={choose} />;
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
    category: address
      .getAll("category")
      .filter((area): area is Category => Object.hasOwn(CATEGORIES, area)),
    sentiment: allowed("sentiment", SENTIMENTS),
    aspect: address.getAll("aspect"),
    from_day: address.get("from_day") ?? "",
    to_day: address.get("to_day") ?? "",
  };
  const change = (changes: Partial<Filters>) => {
    // We read the address again, because after two quick choices `filters` can still be old.
    const query = new URLSearchParams(window.location.search);
    for (const name of Object.keys(changes)) query.delete(name);
    for (const [name, value] of toQuery(changes)) query.append(name, value);
    window.history.replaceState(null, "", `?${query}`); // Next.js notices this too
  };
  return [filters, change];
}

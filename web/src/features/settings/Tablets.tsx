"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { problemText } from "@/lib/api/problems";
import { Button, Field, ProblemNote } from "@/lib/ui";
import { addTablet, getTablets, removeTablet, type PairCode, type Tablet } from "./api";
import { RemoveRow } from "./RemoveRow";
import { Section } from "./Section";

const LOOK_AGAIN_MS = 4_000;

const STATUSES: Record<Tablet["status"], string> = {
  paired: "Connected",
  waiting: "Waiting for its code",
  code_expired: "The code is too old. Remove this tablet and add it again.",
};

export function Tablets() {
  const queries = useQueryClient();
  const [name, setName] = useState("");
  const tablets = useQuery({
    queryKey: ["tablets"],
    queryFn: getTablets,
    // Someone is typing the code right now, and the owner wants to see that it worked.
    refetchInterval: ({ state }) =>
      state.data?.some(({ status }) => status === "waiting") ? LOOK_AGAIN_MS : false,
  });
  const adding = useMutation({
    mutationFn: addTablet,
    onSuccess: () => {
      setName("");
      return queries.invalidateQueries({ queryKey: ["tablets"] });
    },
  });
  const problem = adding.error ?? tablets.error;
  const newTablet = tablets.data?.find(({ id }) => id === adding.data?.id);

  function submit(event: FormEvent) {
    event.preventDefault();
    adding.mutate(name);
  }

  return (
    <Section
      title="Tablets"
      about="Customers speak into these. If a tablet is lost, remove it here and it can't send anything more."
    >
      {tablets.data?.length === 0 && <p>No tablets yet. Give the first one a name.</p>}
      <ul>
        {tablets.data?.map((tablet) => (
          <RemoveRow
            key={tablet.id}
            name={tablet.name}
            warning="It stops working at once. The feedback it has sent stays here."
            remove={() => removeTablet(tablet.id)}
            list="tablets"
          >
            <p className="font-semibold">{tablet.name}</p>
            <p className="text-base">{STATUSES[tablet.status]}</p>
          </RemoveRow>
        ))}
      </ul>
      {adding.data && newTablet && <NextStep code={adding.data} tablet={newTablet} />}
      <form onSubmit={submit} className="space-y-4">
        <Field
          label="Name of the new tablet"
          value={name}
          onChange={setName}
          maxLength={50}
          hint="Where it stands, for example Table 4 or Counter."
        />
        <ProblemNote text={problem ? problemText(problem) : ""} />
        <Button busy={adding.isPending}>Add tablet</Button>
      </form>
    </Section>
  );
}

function NextStep({ code, tablet }: { code: PairCode; tablet: Tablet }) {
  return (
    <div role="status" className="rounded-lg border border-primary/40 bg-primary/10 p-5">
      {tablet.status === "paired" && <p className="font-semibold">{tablet.name} is connected.</p>}
      {tablet.status === "code_expired" && <p>The code for {tablet.name} is too old now.</p>}
      {tablet.status === "waiting" && (
        <>
          <p>
            On the tablet, open <strong>{window.location.host}/pair</strong> and type:
          </p>
          <p className="my-3 text-4xl font-bold tracking-widest">{code.code}</p>
          <p className="text-base">
            It works once, for {code.works_for_minutes} minutes, and we show it only now. Don&apos;t
            type it in this browser, because that would log you out.
          </p>
        </>
      )}
    </div>
  );
}

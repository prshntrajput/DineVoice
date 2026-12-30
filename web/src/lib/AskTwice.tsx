import { problemText } from "@/lib/api/problems";
import { Button, ProblemNote } from "@/lib/ui";

type Props = {
  warning: string;
  yes: string;
  busy: boolean;
  error: unknown;
  onYes: () => void;
  onKeep: () => void;
};

/** The second question before something is gone. The safe answer has the focus. */
export function AskTwice({ warning, yes, busy, error, onYes, onKeep }: Props) {
  return (
    <div className="space-y-3">
      <p>{warning}</p>
      <ProblemNote text={error ? problemText(error) : ""} />
      <div className="flex flex-wrap gap-3">
        <Button look="danger" busy={busy} onClick={onYes}>
          {yes}
        </Button>
        <Button look="quiet" autoFocus onClick={onKeep}>
          Keep
        </Button>
      </div>
    </div>
  );
}

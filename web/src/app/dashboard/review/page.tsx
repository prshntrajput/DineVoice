import { FeedbackPages } from "@/features/feedback/FeedbackPages";
import { NEEDS_HELP } from "@/features/review/api";

export default function ReviewPage() {
  return (
    <>
      <h1 className="text-4xl font-bold">Review</h1>
      <p className="mt-2 mb-8 max-w-[70ch]">
        The AI could not understand these. Open one, read or listen, and write down what the
        customer said.
      </p>
      <FeedbackPages filters={NEEDS_HELP} empty={<p>Nothing needs your help right now.</p>} />
    </>
  );
}

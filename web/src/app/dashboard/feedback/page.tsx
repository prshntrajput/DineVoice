import { Suspense } from "react";
import { FeedbackList } from "@/features/feedback/FeedbackList";

export default function FeedbackPage() {
  // The filters are in the address, and the server does not know them when it builds this page.
  return (
    <Suspense>
      <FeedbackList />
    </Suspense>
  );
}

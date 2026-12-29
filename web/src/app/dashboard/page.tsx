import { Suspense } from "react";
import { Overview } from "@/features/analytics/Overview";

export default function HomePage() {
  // The period is in the address, and the server does not know it when it builds this page.
  return (
    <Suspense>
      <Overview />
    </Suspense>
  );
}

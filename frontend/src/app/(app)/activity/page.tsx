import type { Metadata } from "next";
import { Suspense } from "react";
import { ActivityScreen } from "@/components/activity/activity-screen";

export const metadata: Metadata = { title: "Recent Activity" };

export default function ActivityPage() {
  // Filters are read from the URL, which is only known in the browser.
  return (
    <Suspense>
      <ActivityScreen />
    </Suspense>
  );
}

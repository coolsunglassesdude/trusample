import type { Metadata } from "next";
import { DemoExit } from "@/components/demo/demo-gate";

export const metadata: Metadata = { title: "Leaving the demo" };

export default function DemoExitPage() {
  return <DemoExit />;
}

import type { Metadata } from "next";
import { DemoEntry } from "@/components/demo/demo-gate";

export const metadata: Metadata = { title: "Interactive Demo" };

export default function DemoPage() {
  return <DemoEntry />;
}

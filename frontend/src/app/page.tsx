import type { Metadata } from "next";
import { LandingPage } from "@/components/landing/landing-page";

export const metadata: Metadata = {
  title: { absolute: "TruSample | Reliable research begins with reliable data" },
};

export default function HomePage() {
  return <LandingPage />;
}

import type { Metadata } from "next";
import { isDraft } from "@/components/legal/operator";
import { PrivacyPolicy } from "@/components/legal/privacy-policy";

export const metadata: Metadata = {
  title: "Privacy Policy",
  // Search engines should not show a draft.
  robots: isDraft ? { index: false } : undefined,
};

export default function Page() {
  return <PrivacyPolicy />;
}

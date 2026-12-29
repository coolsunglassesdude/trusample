import type { Metadata } from "next";
import { isDraft } from "@/components/legal/operator";
import { TermsOfService } from "@/components/legal/terms-of-service";

export const metadata: Metadata = {
  title: "Terms of Service",
  // Search engines should not show a draft.
  robots: isDraft ? { index: false } : undefined,
};

export default function Page() {
  return <TermsOfService />;
}

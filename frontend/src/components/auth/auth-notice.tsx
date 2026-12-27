"use client";

import { TriangleAlert } from "lucide-react";
import Link from "next/link";
import { routes } from "@/navigation/routes";
import { services } from "@/services";

/** Says before anyone types that accounts do not work. Disappears once a backend handles them. */
export function AuthNotice() {
  if (services.auth.available) return null;
  return (
    <aside
      aria-label="Account status"
      className="mb-5 flex gap-3 rounded-xl border border-warning-line bg-warning-soft px-4 py-3"
    >
      <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
      <div>
        <p className="font-semibold">Accounts are not available yet</p>
        <p className="mt-0.5 text-[13px]">
          This is a preview. Nothing you type here is saved or sent, so please do not use a real
          password.
        </p>
        <Link
          href={routes.dashboard}
          className="mt-1.5 inline-block text-[13px] font-semibold text-brand hover:underline"
        >
          Open TruSample without an account
        </Link>
      </div>
    </aside>
  );
}

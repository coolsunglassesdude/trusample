import type { Metadata } from "next";
import { ButtonLink } from "@/components/shared/button";
import { routes } from "@/navigation/routes";

export const metadata: Metadata = { title: "Page not found" };

export default function NotFound() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center px-6 text-center">
      <h1 className="text-2xl font-extrabold tracking-tight">Page not found</h1>
      <p className="mt-2 text-muted">This address does not match any TruSample screen.</p>
      <ButtonLink href={routes.dashboard} variant="primary" className="mt-5">
        Go to Dashboard
      </ButtonLink>
    </main>
  );
}

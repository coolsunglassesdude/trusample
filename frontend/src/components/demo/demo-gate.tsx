"use client";

import { useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";
import { ButtonLink } from "@/components/shared/button";
import { Logo } from "@/components/shared/logo";
import { routes } from "@/navigation/routes";
import { demoMode } from "@/services";

/** Starts the demo and opens the existing app in it. */
export function DemoEntry() {
  const router = useRouter();
  const [blocked, setBlocked] = useState(false);

  useEffect(() => {
    demoMode.start().then(
      () => router.replace(routes.dashboard),
      // Opening the app without a demo would show it outside Demo Mode.
      () => setBlocked(true),
    );
  }, [router]);

  return (
    <DemoGate title="Interactive Demo">
      {blocked ? (
        <>
          <p role="alert" className="mt-2 max-w-sm text-muted">
            The demo could not start, because this browser does not let the site store data. Allow
            storage for this site, then try again.
          </p>
          <ButtonLink href={routes.home} className="mt-5">
            Back to Home
          </ButtonLink>
        </>
      ) : (
        <p role="status" className="mt-2 text-muted">
          Opening the demo
        </p>
      )}
    </DemoGate>
  );
}

/** Ends the demo once no app screen is open any more, then returns to the landing page. */
export function DemoExit() {
  const router = useRouter();
  useEffect(() => {
    demoMode.exit();
    router.replace(routes.home);
  }, [router]);
  return (
    <DemoGate title="Leaving the demo">
      <p role="status" className="mt-2 text-muted">
        Removing your demo data
      </p>
    </DemoGate>
  );
}

function DemoGate({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center px-6 text-center">
      <Logo className="mb-6 h-12" />
      <h1 className="text-2xl font-extrabold tracking-tight">{title}</h1>
      {children}
    </main>
  );
}

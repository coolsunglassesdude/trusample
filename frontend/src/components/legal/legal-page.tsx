import Link from "next/link";
import type { ReactNode } from "react";
import { Logo } from "@/components/shared/logo";
import { routes } from "@/navigation/routes";
import { operator } from "./operator";

interface LegalPageProps {
  title: string;
  version: number;
  intro: ReactNode;
  children: ReactNode;
}

export function LegalPage({ title, version, intro, children }: LegalPageProps) {
  return (
    <div className="mx-auto max-w-3xl px-5 py-8 sm:px-8 sm:py-12">
      <header>
        <Link href={routes.home} aria-label="TruSample home" className="inline-block">
          <Logo className="h-9" />
        </Link>
      </header>
      <main className="mt-10 text-base text-pretty">
        <h1 className="text-3xl font-extrabold tracking-tight">{title}</h1>
        <p className="mt-2 text-sm text-muted">
          Version {version},{" "}
          {operator.effectiveDate ? `in force from ${operator.effectiveDate}` : "not in force yet"}
        </p>
        <div className="mt-6 space-y-3">{intro}</div>
        <div className="mt-10 space-y-10">{children}</div>
      </main>
      <footer className="mt-14 flex flex-wrap gap-x-6 gap-y-2 border-t border-line pt-6 text-muted">
        <Link href={routes.privacy} className="hover:text-ink">
          Privacy Policy
        </Link>
        <Link href={routes.terms} className="hover:text-ink">
          Terms of Service
        </Link>
        <Link href={routes.home} className="hover:text-ink">
          Home
        </Link>
      </footer>
    </div>
  );
}

export function LegalSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-3">
      <h2 className="text-xl font-bold text-brand">{title}</h2>
      {children}
    </section>
  );
}

export function LegalList({ children }: { children: ReactNode }) {
  return <ul className="list-disc space-y-2 pl-5">{children}</ul>;
}

export function ContactEmail() {
  return <LegalLink href={`mailto:${operator.contactEmail}`}>{operator.contactEmail}</LegalLink>;
}

export function LegalLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link href={href} className="font-semibold text-brand underline underline-offset-2">
      {children}
    </Link>
  );
}

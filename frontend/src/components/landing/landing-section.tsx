import type { ReactNode } from "react";
import { cn } from "@/utils/cn";
import type { sectionLinks } from "./landing-links";
import { Reveal } from "./reveal";

interface LandingSectionProps {
  id: (typeof sectionLinks)[number]["id"];
  title: string;
  description?: string;
  tinted?: boolean;
  /** Puts the heading beside the content on wide screens. */
  split?: boolean;
  children: ReactNode;
}

export function LandingSection({
  id,
  title,
  description,
  tinted,
  split,
  children,
}: LandingSectionProps) {
  const titleId = `${id}-title`;
  return (
    <section
      id={id}
      aria-labelledby={titleId}
      className={cn("scroll-mt-16 py-20 sm:py-28", tinted && "bg-brand-tint/70")}
    >
      <div
        className={cn(
          "mx-auto max-w-7xl px-5 sm:px-8",
          split && "lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.9fr)] lg:gap-16",
        )}
      >
        <Reveal className="mb-12 max-w-2xl sm:mb-14">
          <h2
            id={titleId}
            className="text-3xl font-extrabold tracking-tight text-balance sm:text-4xl"
          >
            {title}
          </h2>
          {description && (
            <p className="mt-4 text-base text-pretty text-muted sm:text-lg">{description}</p>
          )}
        </Reveal>
        {children}
      </div>
    </section>
  );
}

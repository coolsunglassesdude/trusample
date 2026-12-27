import type { ReportSection } from "@/types";
import { cn } from "@/utils/cn";

const headings = {
  1: { tag: "h4", className: "text-base font-bold text-brand" },
  2: { tag: "h5", className: "font-bold" },
  3: { tag: "h6", className: "text-[13px] font-bold" },
} as const;

const spacing = { 1: "mt-6", 2: "mt-5", 3: "mt-3" } as const;

/** The content of the PDF as text, so it can be read on any device. */
export function ReportPreview({ name, sections }: { name: string; sections: ReportSection[] }) {
  return (
    <div
      role="region"
      aria-label={`Preview of ${name}`}
      tabIndex={0}
      className="max-h-[28rem] overflow-y-auto rounded-lg border border-line bg-white px-5 py-5 shadow-xs sm:px-8"
    >
      {sections.map((section, index) => {
        const { tag: Heading, className } = headings[section.level];
        return (
          <section key={index} className={cn(index > 0 && spacing[section.level])}>
            <Heading className={className}>{section.title}</Heading>
            {section.paragraphs?.map((paragraph) => (
              <p key={paragraph} className="mt-1.5">
                {paragraph}
              </p>
            ))}
            {section.facts && (
              <dl className="mt-1.5 space-y-1 text-[13px]">
                {section.facts.map((fact) => (
                  <div key={fact.label} className="gap-4 sm:flex">
                    <dt className="shrink-0 text-muted sm:w-40">{fact.label}</dt>
                    <dd className="min-w-0 wrap-anywhere">{fact.value}</dd>
                  </div>
                ))}
              </dl>
            )}
            {section.items && (
              <ul className="mt-1.5 list-disc space-y-1 pl-5 marker:text-brand-accent">
                {section.items.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}

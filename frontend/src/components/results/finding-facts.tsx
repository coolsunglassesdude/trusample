import Link from "next/link";
import type { ReactNode } from "react";
import { documentHref } from "@/navigation/routes";
import type { Finding } from "@/types";
import { pluralize } from "@/utils/format";

/** Where a finding applies, in a few words. */
export function describeArea({ column, rows }: Finding): string {
  const place = column ?? "Whole dataset";
  return rows.length > 0 ? `${place}, ${pluralize(rows.length, "row")}` : place;
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="gap-4 py-2.5 sm:flex">
      <dt className="shrink-0 text-muted sm:w-40">{label}</dt>
      <dd className="min-w-0 font-semibold break-words">{children}</dd>
    </div>
  );
}

/** What Python observed and the rule it applied. */
export function FindingFacts({ projectId, finding }: { projectId: string; finding: Finding }) {
  const { requirement } = finding;
  const href = requirement && documentHref(projectId, requirement.methodology.documentId);
  return (
    <dl className="divide-y divide-line border-y border-line">
      <Fact label="Affected column">{finding.column ?? "Not limited to one column"}</Fact>
      {finding.evidence.map((item) => (
        <Fact key={item.label} label={item.label}>
          {item.value}
        </Fact>
      ))}
      <Fact label="Detection rule">
        <span className="font-normal">{finding.rule}</span>
        {requirement && (
          <>
            <span className="mt-1.5 block">{requirement.statement}</span>
            <span className="mt-0.5 block text-[13px] font-normal text-muted">
              {href && (
                <Link href={href} className="font-semibold text-brand hover:underline">
                  {requirement.methodology.filename} v{requirement.methodology.version}
                </Link>
              )}
              {requirement.source && `, ${requirement.source}`}
            </span>
          </>
        )}
      </Fact>
    </dl>
  );
}

"use client";

import { LoaderCircle, RotateCw, Sparkles } from "lucide-react";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { FindingFacts } from "@/components/results/finding-facts";
import { StatusBadge } from "@/components/shared/badge";
import { Button } from "@/components/shared/button";
import { Card } from "@/components/shared/card";
import { Select } from "@/components/shared/form";
import { Passage } from "@/components/shared/passage";
import { SeverityBadge } from "@/components/shared/severity";
import { EmptyState, InlineError } from "@/components/shared/states";
import { datasetHref, runHref } from "@/navigation/routes";
import type {
  DatasetVersionRef,
  Explanation,
  Finding,
  FindingExplanations,
  RunExplanations,
} from "@/types";
import { cn } from "@/utils/cn";
import { formatDateTime } from "@/utils/format";
import { engineLabels } from "@/utils/labels";
import { FeedbackForm } from "./feedback-form";

interface ExplanationViewProps {
  projectId: string;
  dataset: DatasetVersionRef;
  finding: Finding;
  item: FindingExplanations;
  /** True while any request of this run is still working. */
  busy: boolean;
  onGenerate: (findingIds: string[]) => void;
  onChange: (next: RunExplanations) => void;
}

/** One finding with its explanation and the research passages behind it. */
export function ExplanationView({
  projectId,
  dataset,
  finding,
  item,
  busy,
  onGenerate,
  onChange,
}: ExplanationViewProps) {
  // Null follows the newest version, including one that arrives later.
  const [chosen, setChosen] = useState<number | null>(null);
  const { versions, status } = item;
  const explanation = versions.find((version) => version.version === chosen) ?? versions[0];
  const generate = () => {
    setChosen(null);
    onGenerate([finding.id]);
  };

  return (
    <div
      className={cn(
        "grid items-start gap-6",
        explanation && "min-[1400px]:grid-cols-[minmax(0,1fr)_19rem]",
      )}
    >
      <Card className="min-w-0 space-y-6 p-5 sm:p-6">
        <FindingSummary projectId={projectId} finding={finding} />
        {status === "generating" && (
          <p
            role="status"
            className="flex items-center gap-2 rounded-lg border border-info-line bg-info-soft px-3 py-2 text-info"
          >
            <LoaderCircle aria-hidden className="size-4 shrink-0 motion-safe:animate-spin" />
            Writing {explanation ? "a new version" : "the explanation"}. This page updates by
            itself.
          </p>
        )}
        {status === "failed" && (
          <div className="space-y-3">
            <InlineError>
              {item.failureReason ?? "The explanation could not be generated."}
              {explanation ? " Your earlier versions are still here." : ""}
            </InlineError>
            <Button size="sm" disabled={busy} onClick={generate}>
              <RotateCw aria-hidden className="size-4" />
              Try again
            </Button>
          </div>
        )}
        {status === "not_generated" && (
          <EmptyState
            icon={Sparkles}
            title="Not explained yet"
            description="Claude is only asked when you choose to. It sees this finding with its evidence, the project and experiment names, the confirmed requirements and related passages from the Research Set."
            action={
              <Button disabled={busy} onClick={generate}>
                Explain this finding
              </Button>
            }
          />
        )}
        {explanation && (
          <>
            <VersionBar
              explanation={explanation}
              versions={versions}
              onChoose={setChosen}
              onRegenerate={status === "completed" ? generate : undefined}
              busy={busy}
            />
            <Sections explanation={explanation} />
            <FeedbackForm
              key={explanation.id}
              projectId={projectId}
              explanation={explanation}
              onChange={onChange}
            />
          </>
        )}
      </Card>
      {explanation && (
        <ResearchEvidence projectId={projectId} dataset={dataset} explanation={explanation} />
      )}
    </div>
  );
}

function FindingSummary({ projectId, finding }: { projectId: string; finding: Finding }) {
  const results = runHref(projectId, "results", finding.runId, finding.id);
  return (
    <header>
      <h2 className="text-lg leading-snug font-bold text-balance">{finding.title}</h2>
      <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
        <SeverityBadge severity={finding.severity} />
        <span className="text-muted">Detected by Python, {engineLabels[finding.engine]}</span>
      </div>
      <details className="mt-3">
        <summary className="w-fit cursor-pointer text-[13px] font-semibold text-brand hover:underline">
          Recorded evidence and rule
        </summary>
        <div className="mt-3 space-y-3">
          <FindingFacts projectId={projectId} finding={finding} />
          <Link href={results} className="text-[13px] font-semibold text-brand hover:underline">
            Open in Validation Results
          </Link>
        </div>
      </details>
    </header>
  );
}

interface VersionBarProps {
  explanation: Explanation;
  versions: Explanation[];
  onChoose: (version: number) => void;
  onRegenerate?: () => void;
  busy: boolean;
}

function VersionBar({ explanation, versions, onChoose, onRegenerate, busy }: VersionBarProps) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
      <div className="min-w-0 text-[13px]">
        <p className="font-semibold">Written by: {explanation.generatedBy}</p>
        <p className="text-muted">
          Version {explanation.version}, {formatDateTime(explanation.generatedAt)}
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        {versions.length > 1 && (
          <Select
            aria-label="Explanation version"
            value={String(explanation.version)}
            onChange={(event) => onChoose(Number(event.target.value))}
            options={versions.map((item, index) => ({
              value: String(item.version),
              label: index === 0 ? `Version ${item.version} (current)` : `Version ${item.version}`,
            }))}
            className="w-44"
          />
        )}
        {onRegenerate && (
          <Button disabled={busy} onClick={onRegenerate}>
            <RotateCw aria-hidden className="size-4" />
            Regenerate
          </Button>
        )}
      </div>
    </div>
  );
}

function ExplanationSection({
  title,
  badge,
  children,
}: {
  title: string;
  badge?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h3 className="font-bold">{title}</h3>
        {badge}
      </div>
      {children}
    </section>
  );
}

function BulletList({ items }: { items: string[] }) {
  return (
    <ul className="list-disc space-y-1 pl-5 marker:text-gray-400">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  );
}

function Sections({ explanation }: { explanation: Explanation }) {
  return (
    <div className="max-w-prose space-y-5">
      <ExplanationSection title="What was detected?">
        <p>{explanation.detected}</p>
      </ExplanationSection>
      <ExplanationSection title="Why does this matter?">
        <p>{explanation.significance}</p>
      </ExplanationSection>
      <ExplanationSection
        title="Possible causes"
        badge={<span className="text-[13px] text-muted">Possibilities, not confirmed facts</span>}
      >
        <BulletList items={explanation.causes} />
      </ExplanationSection>
      <ExplanationSection title="Recommended investigations">
        <BulletList items={explanation.investigations} />
      </ExplanationSection>
      <ExplanationSection
        title="Evidence and limitations"
        badge={
          !explanation.sufficientEvidence && (
            <StatusBadge tone="amber">Insufficient evidence</StatusBadge>
          )
        }
      >
        <BulletList items={explanation.limitations} />
      </ExplanationSection>
    </div>
  );
}

function ResearchEvidence({
  projectId,
  dataset,
  explanation,
}: {
  projectId: string;
  dataset: DatasetVersionRef;
  explanation: Explanation;
}) {
  const { passages } = explanation;
  const overview = datasetHref(projectId, dataset.datasetId, dataset.version);
  return (
    <aside aria-labelledby="research-evidence" className="min-w-0">
      <Card className="p-5">
        <h2 id="research-evidence" className="text-base font-bold">
          Research evidence
        </h2>
        <p className="mt-0.5 mb-4 text-[13px] text-muted">
          Background from your Research Set, never a validation rule.
        </p>
        {passages.length > 0 ? (
          <ul className="divide-y divide-line">
            {passages.map((passage) => (
              <Passage key={passage.id} projectId={projectId} passage={passage} />
            ))}
          </ul>
        ) : (
          <p className="font-semibold">No relevant passages were found for this finding.</p>
        )}
        <Link
          href={`${overview}&panel=research`}
          className="mt-4 inline-block text-[13px] font-semibold text-brand hover:underline"
        >
          Review the Research Set
        </Link>
      </Card>
    </aside>
  );
}

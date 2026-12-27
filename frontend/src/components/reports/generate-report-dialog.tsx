"use client";

import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/shared/button";
import { Modal } from "@/components/shared/dialog";
import { Field, Select } from "@/components/shared/form";
import { RadioCards } from "@/components/shared/radio-cards";
import { InlineError } from "@/components/shared/states";
import { useResource } from "@/hooks/use-resource";
import { useSubmission } from "@/hooks/use-submission";
import { runHref } from "@/navigation/routes";
import { services } from "@/services";
import {
  includesExplanations,
  REPORT_TYPES,
  type ReportSummary,
  type ReportType,
  type ValidationRunSummary,
} from "@/types";
import { pluralize } from "@/utils/format";
import { reportTypeLabels } from "@/utils/labels";

/** What the dialog starts with. Null keeps it closed. */
export interface ReportDraft {
  runId: string;
  type: ReportType;
}

interface GenerateReportDialogProps {
  projectId: string;
  draft: ReportDraft | null;
  /** Completed runs only. */
  runs: ValidationRunSummary[];
  reports: ReportSummary[];
  onClose: () => void;
  onRequested: (report: ReportSummary) => void;
}

export function GenerateReportDialog({ draft, onClose, ...props }: GenerateReportDialogProps) {
  return (
    <Modal
      open={draft !== null}
      onClose={onClose}
      title="Generate a report"
      description="The PDF records the run, its findings and your review as they are now."
    >
      {draft && <ReportForm draft={draft} onClose={onClose} {...props} />}
    </Modal>
  );
}

/** Mounted only while the dialog is open, so it always starts from the draft. */
function ReportForm({
  projectId,
  draft,
  runs,
  reports,
  onClose,
  onRequested,
}: GenerateReportDialogProps & { draft: ReportDraft }) {
  const [runId, setRunId] = useState(draft.runId);
  const [chosenType, setType] = useState(draft.type);
  const { submit, saving, failure } = useSubmission();
  const run = useResource(`explanations:${projectId}:${runId}`, () =>
    services.explanations.get(projectId, runId),
  );

  const total = run.data?.findings.length ?? 0;
  const explained = run.data?.explanations.filter((item) => item.versions.length > 0).length ?? 0;
  const type = explained === 0 && run.data ? "validation" : chosenType;
  const previous = reports.filter((item) => item.runId === runId && item.type === type);
  const version = Math.max(0, ...previous.map((item) => item.version)) + 1;
  const explanations = runHref(projectId, "explanations", runId);

  return (
    <div className="space-y-4">
      <Field label="Validation run">
        {(control) => (
          <Select
            {...control}
            value={runId}
            onChange={(event) => setRunId(event.target.value)}
            options={runs.map((item) => ({
              value: item.id,
              label: `${item.id}, ${item.dataset.name} v${item.dataset.version}`,
            }))}
          />
        )}
      </Field>
      <RadioCards
        legend="Report type"
        stacked
        value={type}
        onChange={setType}
        options={REPORT_TYPES.map((value) => ({
          value,
          ...reportTypeLabels[value],
          disabled: includesExplanations(value) && explained === 0,
        }))}
      />
      <div className="min-h-10 text-[13px] text-muted">
        {run.status === "loading" && <p>Checking this run for AI explanations.</p>}
        {run.error && (
          <div className="flex flex-wrap items-center gap-2">
            <InlineError>{run.error.message}</InlineError>
            <Button size="sm" onClick={run.reload}>
              Retry
            </Button>
          </div>
        )}
        {run.data && explained === 0 && (
          <p>
            This run has no AI explanations yet, so only the Validation Report is available.{" "}
            <Link href={explanations} className="font-semibold text-brand hover:underline">
              Open AI Explanations
            </Link>
          </p>
        )}
        {run.data && explained > 0 && (
          <p>
            {explained} of {pluralize(total, "finding")} explained.
            {includesExplanations(type) &&
              explained < total &&
              " The report leaves out explanations that do not exist yet."}
          </p>
        )}
        {version > 1 && <p>This will be version {version}. Earlier versions are kept.</p>}
      </div>
      {failure && <InlineError>{failure}</InlineError>}
      <div className="flex justify-end gap-2">
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="primary"
          busy={saving}
          disabled={!run.data}
          onClick={() =>
            submit(() => services.reports.generate(projectId, runId, type), onRequested)
          }
        >
          Generate Report
        </Button>
      </div>
    </div>
  );
}

"use client";

import { Check, ShieldAlert } from "lucide-react";
import { StatusBadge } from "@/components/shared/badge";
import { Button, ButtonLink } from "@/components/shared/button";
import { Card, Section } from "@/components/shared/card";
import { Field, Select } from "@/components/shared/form";
import { EmptyState, InlineError } from "@/components/shared/states";
import { useSubmission } from "@/hooks/use-submission";
import { documentHref, projectScreenHref, routes } from "@/navigation/routes";
import { services } from "@/services";
import type { ColumnMapping as Mapping, DatasetOverview } from "@/types";
import { pluralize } from "@/utils/format";
import { mappingStatusLabels } from "@/utils/labels";

interface ColumnMappingProps {
  overview: DatasetOverview;
  onChange: (next: DatasetOverview) => void;
  onMethodologyChange: (documentId: string) => void;
}

/** Links columns to methodology variables. Nothing counts until the researcher confirms it. */
export function ColumnMapping({ overview, onChange, onMethodologyChange }: ColumnMappingProps) {
  const { dataset, methodology, methodologies, mappings, variables } = overview;
  const { submit, saving, failure } = useSubmission();
  if (!methodology) return <NoMethodology overview={overview} />;

  const selection = {
    datasetId: dataset.datasetId,
    version: dataset.version,
    methodologyId: methodology.documentId,
  };
  const save = (column: string, variable: string | null) =>
    submit(() => services.datasets.setMapping(selection, column, variable), onChange);

  const suggested = mappings.filter((item) => item.status === "suggested").length;
  const confirmed = new Map(
    mappings
      .filter((item) => item.status === "confirmed")
      .map((item) => [item.variable, item.column]),
  );
  const unmatched = variables.filter(
    (variable) => !mappings.some((item) => item.variable === variable),
  );

  return (
    <Section
      id="column-mapping"
      title="Column mapping"
      action={
        suggested > 0 && (
          <Button
            size="sm"
            variant="primary"
            busy={saving}
            onClick={() =>
              submit(() => services.datasets.confirmSuggestedMappings(selection), onChange)
            }
          >
            Confirm {pluralize(suggested, "exact match", "exact matches")}
          </Button>
        )
      }
    >
      <Card>
        <div className="border-b border-line px-5 py-4">
          {methodologies.length > 1 ? (
            <div className="max-w-md">
              <Field label="Map to methodology">
                {(control) => (
                  <Select
                    {...control}
                    value={methodology.documentId}
                    disabled={saving}
                    onChange={(event) => onMethodologyChange(event.target.value)}
                    options={methodologies.map((item) => ({
                      value: item.documentId,
                      label: `${item.filename} v${item.version}`,
                    }))}
                  />
                )}
              </Field>
            </div>
          ) : (
            <p>
              <span className="text-muted">Methodology </span>
              <span className="font-semibold break-all">
                {methodology.filename} v{methodology.version}
              </span>
            </p>
          )}
          <p className="mt-2 text-muted">
            {variables.length === 0
              ? "This methodology has no confirmed list of required variables, so there is nothing to map to."
              : "Confirm which variable each column holds. Leave a column unmapped if the methodology does not mention it."}
          </p>
        </div>
        {variables.length > 0 && (
          <ul className="divide-y divide-line">
            {mappings.map((mapping) => (
              <MappingRow
                key={mapping.column}
                mapping={mapping}
                variables={variables}
                confirmed={confirmed}
                disabled={saving}
                onSave={save}
              />
            ))}
          </ul>
        )}
        {unmatched.length > 0 && (
          <p className="border-t border-line bg-subtle px-5 py-3 text-muted">
            No column yet for{" "}
            <span className="font-semibold text-ink">{unmatched.join(", ")}</span>. Validation
            reports required variables that have no column.
          </p>
        )}
      </Card>
      {failure && (
        <div className="mt-3">
          <InlineError>{failure}</InlineError>
        </div>
      )}
    </Section>
  );
}

interface MappingRowProps {
  mapping: Mapping;
  variables: string[];
  /** Confirmed variables and the column each belongs to. */
  confirmed: Map<string | null, string>;
  disabled: boolean;
  onSave: (column: string, variable: string | null) => void;
}

function MappingRow({ mapping, variables, confirmed, disabled, onSave }: MappingRowProps) {
  const { column, variable } = mapping;
  const status = mappingStatusLabels[mapping.status];
  const undecided = mapping.status === "suggested" || mapping.status === "needs_review";
  return (
    <li className="grid items-center gap-x-4 gap-y-2 px-5 py-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_13.5rem]">
      <p className="font-semibold break-all">{column}</p>
      <Select
        aria-label={`Variable for ${column}`}
        value={variable ?? ""}
        disabled={disabled}
        onChange={(event) => onSave(column, event.target.value || null)}
        options={[
          { value: "", label: "Not mapped" },
          ...variables.map((item) => {
            const owner = confirmed.get(item);
            const taken = owner !== undefined && owner !== column;
            return { value: item, label: taken ? `${item} (${owner})` : item, disabled: taken };
          }),
        ]}
      />
      <div className="flex min-h-8 items-center justify-between gap-2">
        <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
        {undecided && (
          <Button
            size="sm"
            disabled={disabled}
            aria-label={`Confirm ${column} as ${variable}`}
            onClick={() => onSave(column, variable)}
          >
            <Check aria-hidden className="size-4" />
            Confirm
          </Button>
        )}
      </div>
    </li>
  );
}

function NoMethodology({ overview }: { overview: DatasetOverview }) {
  const { projectId, unverifiedMethodology } = overview;
  const href = unverifiedMethodology
    ? documentHref(projectId, unverifiedMethodology.documentId)
    : projectScreenHref(projectId, "brain");
  return (
    <Section id="column-mapping" title="Column mapping">
      <EmptyState
        icon={ShieldAlert}
        title="No verified methodology"
        description={
          unverifiedMethodology
            ? `Review and verify ${unverifiedMethodology.filename} to map columns to its variables.`
            : "Upload the methodology for this experiment and verify it to map columns to its variables."
        }
        action={
          <ButtonLink href={href ?? routes.project(projectId)}>
            {unverifiedMethodology ? "Review methodology" : "Open Project Brain"}
          </ButtonLink>
        }
      />
    </Section>
  );
}

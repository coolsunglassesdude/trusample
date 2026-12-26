"use client";

import { FileSpreadsheet, X } from "lucide-react";
import { useState } from "react";
import { Button, IconButton } from "@/components/shared/button";
import { Card, Section } from "@/components/shared/card";
import { Field, Select, type SelectOption, TextInput } from "@/components/shared/form";
import type { DatasetTarget } from "@/services";
import type { DatasetVersionSummary, Experiment } from "@/types";
import { formatBytes, pluralize } from "@/utils/format";

export const NEW_DATASET = "new";

/** A chosen file waiting for the details that registration needs. */
export interface StagedDataset {
  id: string;
  file: File;
  /** NEW_DATASET, or the id of the dataset that gets a new version. */
  target: string;
  name: string;
  experimentId: string;
  description: string;
}

export function stageFile(file: File, target: string, experimentId: string): StagedDataset {
  const words = file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim();
  return {
    id: crypto.randomUUID(),
    file,
    target,
    name: words.charAt(0).toUpperCase() + words.slice(1),
    experimentId,
    description: "",
  };
}

interface FieldErrors {
  name?: string;
  experiment?: string;
}

function findErrors(
  item: StagedDataset,
  staged: StagedDataset[],
  datasets: DatasetVersionSummary[],
): FieldErrors {
  if (item.target !== NEW_DATASET) return {};
  const errors: FieldErrors = {};
  const name = item.name.trim().toLowerCase();
  if (!name) errors.name = "Enter a dataset name.";
  else if (datasets.some((dataset) => dataset.name.toLowerCase() === name)) {
    errors.name = "This name is taken. Rename it, or register the file as a new version.";
  } else if (
    staged.some(
      (other) =>
        other.id !== item.id &&
        other.target === NEW_DATASET &&
        other.name.trim().toLowerCase() === name,
    )
  ) {
    errors.name = "Another file in this list has the same name.";
  }
  if (!item.experimentId) errors.experiment = "Choose an experiment.";
  return errors;
}

function toTarget(item: StagedDataset): DatasetTarget {
  if (item.target !== NEW_DATASET) return { kind: "version", datasetId: item.target };
  const { name, experimentId, description } = item;
  return { kind: "new", name, experimentId, description };
}

interface StagedFilesProps {
  staged: StagedDataset[];
  /** The latest version of each registered dataset. */
  datasets: DatasetVersionSummary[];
  experiments: Experiment[];
  onChange: (staged: StagedDataset[]) => void;
  onUpload: (entries: { file: File; input: DatasetTarget }[]) => void;
}

export function StagedFiles({
  staged,
  datasets,
  experiments,
  onChange,
  onUpload,
}: StagedFilesProps) {
  const [showErrors, setShowErrors] = useState(false);
  const newItems = staged.filter((item) => item.target === NEW_DATASET);
  const experimentOptions = [
    { value: "", label: "Choose an experiment" },
    ...experiments.map((experiment) => ({ value: experiment.id, label: experiment.name })),
  ];

  function update(id: string, changes: Partial<StagedDataset>) {
    onChange(staged.map((item) => (item.id === id ? { ...item, ...changes } : item)));
  }

  function handleUpload() {
    const invalid = staged.some(
      (item) => Object.keys(findErrors(item, staged, datasets)).length > 0,
    );
    if (invalid) {
      setShowErrors(true);
      return;
    }
    onUpload(staged.map((item) => ({ file: item.file, input: toTarget(item) })));
  }

  return (
    <Section id="staged-files" title="Add details before uploading">
      {newItems.length > 1 && experiments.length > 1 && (
        <div className="mb-3 sm:max-w-xs">
          <Field label="Set experiment for all new datasets">
            {(control) => (
              <Select
                {...control}
                value=""
                onChange={(event) =>
                  onChange(
                    staged.map((item) => ({ ...item, experimentId: event.target.value })),
                  )
                }
                options={experimentOptions}
              />
            )}
          </Field>
        </div>
      )}
      <ul className="space-y-3">
        {staged.map((item) => (
          <li key={item.id}>
            <StagedFile
              item={item}
              errors={findErrors(item, staged, datasets)}
              showErrors={showErrors}
              datasets={datasets}
              experimentOptions={experimentOptions}
              onChange={(changes) => update(item.id, changes)}
              onRemove={() => onChange(staged.filter((other) => other.id !== item.id))}
            />
          </li>
        ))}
      </ul>
      <div className="mt-4 flex justify-end gap-2">
        <Button onClick={() => onChange([])}>Cancel</Button>
        <Button variant="primary" onClick={handleUpload}>
          Upload {pluralize(staged.length, "file")}
        </Button>
      </div>
    </Section>
  );
}

interface StagedFileProps {
  item: StagedDataset;
  errors: FieldErrors;
  showErrors: boolean;
  datasets: DatasetVersionSummary[];
  experimentOptions: SelectOption[];
  onChange: (changes: Partial<StagedDataset>) => void;
  onRemove: () => void;
}

function StagedFile({
  item,
  errors,
  showErrors,
  datasets,
  experimentOptions,
  onChange,
  onRemove,
}: StagedFileProps) {
  const existing = datasets.find((dataset) => dataset.datasetId === item.target);
  // A name clash is worth showing at once because the name was filled in automatically.
  const nameError = showErrors || item.name.trim() ? errors.name : undefined;
  return (
    <Card className="p-5">
      <div className="mb-4 flex items-center gap-3">
        <FileSpreadsheet aria-hidden className="size-5 shrink-0 text-brand-accent" />
        <p className="min-w-0 flex-1 truncate font-semibold" title={item.file.name}>
          {item.file.name}{" "}
          <span className="font-normal text-muted">{formatBytes(item.file.size)}</span>
        </p>
        <IconButton label={`Remove ${item.file.name}`} onClick={onRemove} className="-mr-2">
          <X aria-hidden className="size-4" />
        </IconButton>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <Field label="Register as">
          {(control) => (
            <Select
              {...control}
              value={item.target}
              onChange={(event) => onChange({ target: event.target.value })}
              options={[
                { value: NEW_DATASET, label: "New dataset" },
                ...datasets.map((dataset) => ({
                  value: dataset.datasetId,
                  label: `New version of ${dataset.name}`,
                })),
              ]}
            />
          )}
        </Field>
        {existing ? (
          <p className="self-end pb-2 text-muted">
            Saved as v{existing.version + 1} in {existing.experimentName}. Earlier versions stay
            unchanged.
          </p>
        ) : (
          <>
            <Field label="Dataset name" error={nameError}>
              {(control) => (
                <TextInput
                  {...control}
                  value={item.name}
                  maxLength={120}
                  onChange={(event) => onChange({ name: event.target.value })}
                />
              )}
            </Field>
            <Field
              label="Associated experiment"
              error={showErrors ? errors.experiment : undefined}
            >
              {(control) => (
                <Select
                  {...control}
                  value={item.experimentId}
                  onChange={(event) => onChange({ experimentId: event.target.value })}
                  options={experimentOptions}
                />
              )}
            </Field>
            <Field label="Description" optional>
              {(control) => (
                <TextInput
                  {...control}
                  value={item.description}
                  maxLength={300}
                  onChange={(event) => onChange({ description: event.target.value })}
                />
              )}
            </Field>
          </>
        )}
      </div>
    </Card>
  );
}

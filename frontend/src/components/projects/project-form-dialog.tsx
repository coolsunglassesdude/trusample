"use client";

import { type FormEvent, useState } from "react";
import { Button } from "@/components/shared/button";
import { Modal } from "@/components/shared/dialog";
import { Field, Select, TextArea, TextInput } from "@/components/shared/form";
import { InlineError } from "@/components/shared/states";
import { useSubmission } from "@/hooks/use-submission";
import { services } from "@/services";
import {
  PROJECT_STATUSES,
  type Project,
  type ProjectInput,
  RESEARCH_CATEGORIES,
  type ResearchCategory,
} from "@/types";
import { projectStatusLabels } from "@/utils/labels";

const NAME_LIMIT = 120;
const DESCRIPTION_LIMIT = 500;

interface ProjectFormDialogProps {
  open: boolean;
  onClose: () => void;
  /** Omit to create a project. */
  project?: Project;
  onSaved: (project: Project) => void;
}

export function ProjectFormDialog({ open, onClose, project, onSaved }: ProjectFormDialogProps) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={project ? "Edit project" : "Create a project"}
      description={
        project
          ? undefined
          : "A project holds your experiments, methodology, datasets and validation history."
      }
    >
      <ProjectForm project={project} onCancel={onClose} onSaved={onSaved} />
    </Modal>
  );
}

function ProjectForm({
  project,
  onCancel,
  onSaved,
}: {
  project?: Project;
  onCancel: () => void;
  onSaved: (project: Project) => void;
}) {
  const [name, setName] = useState(project?.name ?? "");
  const [description, setDescription] = useState(project?.description ?? "");
  const [category, setCategory] = useState<ResearchCategory | "">(project?.category ?? "");
  const [status, setStatus] = useState(project?.status ?? "active");
  const [showErrors, setShowErrors] = useState(false);
  const { submit, saving, failure } = useSubmission();

  const nameError = name.trim() ? undefined : "Enter a project name.";
  const categoryError = category ? undefined : "Choose a research category.";

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (nameError || !category) {
      setShowErrors(true);
      return;
    }
    const input: ProjectInput = { name, description, category, status };
    // If this fails, the form stays open with everything the researcher typed.
    submit(
      () =>
        project
          ? services.projects.update(project.id, input)
          : services.projects.create(input),
      onSaved,
    );
  }

  return (
    <form noValidate onSubmit={handleSubmit} className="space-y-4">
      <Field label="Project name" error={showErrors ? nameError : undefined}>
        {(control) => (
          <TextInput
            {...control}
            data-autofocus
            value={name}
            maxLength={NAME_LIMIT}
            onChange={(event) => setName(event.target.value)}
          />
        )}
      </Field>
      <Field label="Description" optional>
        {(control) => (
          <TextArea
            {...control}
            value={description}
            maxLength={DESCRIPTION_LIMIT}
            onChange={(event) => setDescription(event.target.value)}
          />
        )}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Research category" error={showErrors ? categoryError : undefined}>
          {(control) => (
            <Select
              {...control}
              value={category}
              onChange={(event) => setCategory(event.target.value as ResearchCategory | "")}
              options={[
                { value: "", label: "Choose a category" },
                ...RESEARCH_CATEGORIES.map((value) => ({ value, label: value })),
              ]}
            />
          )}
        </Field>
        <Field label="Status">
          {(control) => (
            <Select
              {...control}
              value={status}
              onChange={(event) => setStatus(event.target.value as Project["status"])}
              options={PROJECT_STATUSES.map((value) => ({
                value,
                label: projectStatusLabels[value].label,
              }))}
            />
          )}
        </Field>
      </div>
      {failure && <InlineError>{failure}</InlineError>}
      <div className="flex justify-end gap-2 pt-2">
        <Button onClick={onCancel}>Cancel</Button>
        <Button type="submit" variant="primary" busy={saving}>
          {project ? "Save changes" : "Create project"}
        </Button>
      </div>
    </form>
  );
}

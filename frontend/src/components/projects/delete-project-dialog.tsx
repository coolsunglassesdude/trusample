"use client";

import { Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { Button } from "@/components/shared/button";
import { Modal } from "@/components/shared/dialog";
import { Field, TextInput } from "@/components/shared/form";
import { InlineError } from "@/components/shared/states";
import { useToast } from "@/components/shared/toast";
import { useSubmission } from "@/hooks/use-submission";
import { routes } from "@/navigation/routes";
import { type ProjectOverview, services } from "@/services";
import type { Project } from "@/types";
import { pluralize } from "@/utils/format";

interface DeleteProjectButtonProps {
  project: Project;
  overview: ProjectOverview;
}

/** Deletes the project after the researcher typed its name, because nothing can bring it back. */
export function DeleteProjectButton({ project, overview }: DeleteProjectButtonProps) {
  const [open, setOpen] = useState(false);
  const { experiments, datasets, validationRuns } = overview.statistics;
  const contents = [
    pluralize(experiments, "experiment"),
    pluralize(datasets, "dataset"),
    pluralize(validationRuns, "validation run"),
  ].join(", ");
  return (
    <>
      <Button onClick={() => setOpen(true)}>
        <Trash2 aria-hidden className="size-4" />
        Delete Project
      </Button>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title="Delete this project?"
        description={`Everything in it will be deleted: ${contents}, and all documents, original files, findings, explanations, reports and activity. This cannot be undone.`}
      >
        <DeleteProjectForm project={project} onCancel={() => setOpen(false)} />
      </Modal>
    </>
  );
}

function DeleteProjectForm({ project, onCancel }: { project: Project; onCancel: () => void }) {
  const [typed, setTyped] = useState("");
  const { submit, saving, failure } = useSubmission();
  const showToast = useToast();
  const router = useRouter();
  const matches = plainName(typed) === plainName(project.name);

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!matches) return;
    submit(
      () => services.projects.remove(project.id),
      () => {
        showToast("Project deleted");
        // Not push, so that Back does not lead to a project that is gone.
        router.replace(routes.projects);
      },
    );
  }

  return (
    <form noValidate onSubmit={handleSubmit} className="space-y-4">
      <p className="break-words">
        To confirm, type the project name: <strong>{project.name}</strong>
      </p>
      <Field label="Project name">
        {(control) => (
          <TextInput
            {...control}
            data-autofocus
            autoComplete="off"
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
          />
        )}
      </Field>
      {failure && <InlineError>{failure}</InlineError>}
      <div className="flex justify-end gap-2 pt-2">
        <Button onClick={onCancel}>Cancel</Button>
        <Button type="submit" variant="danger" busy={saving} disabled={!matches}>
          Delete project
        </Button>
      </div>
    </form>
  );
}

/** Repeated spaces look like one on the page, so they cannot be told apart when typing. */
function plainName(name: string): string {
  return name.trim().replace(/\s+/g, " ");
}

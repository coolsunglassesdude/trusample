"use client";

import { Plus } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Button } from "@/components/shared/button";
import { Modal } from "@/components/shared/dialog";
import { Field, TextArea, TextInput } from "@/components/shared/form";
import { InlineError } from "@/components/shared/states";
import { useToast } from "@/components/shared/toast";
import { useSubmission } from "@/hooks/use-submission";
import { services } from "@/services";

interface AddExperimentButtonProps {
  projectId: string;
  onAdded: () => void;
}

export function AddExperimentButton({ projectId, onAdded }: AddExperimentButtonProps) {
  const [open, setOpen] = useState(false);
  const showToast = useToast();
  return (
    <>
      <Button size="sm" onClick={() => setOpen(true)}>
        <Plus aria-hidden className="size-4" />
        Add Experiment
      </Button>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title="Add an experiment"
        description="Datasets and methodology requirements are linked to an experiment."
      >
        <ExperimentForm
          projectId={projectId}
          onCancel={() => setOpen(false)}
          onAdded={() => {
            setOpen(false);
            showToast("Experiment added");
            onAdded();
          }}
        />
      </Modal>
    </>
  );
}

function ExperimentForm({
  projectId,
  onCancel,
  onAdded,
}: AddExperimentButtonProps & { onCancel: () => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [showErrors, setShowErrors] = useState(false);
  const { submit, saving, failure } = useSubmission();
  const nameError = name.trim() ? undefined : "Enter an experiment name.";

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (nameError) {
      setShowErrors(true);
      return;
    }
    submit(() => services.projects.addExperiment(projectId, { name, description }), onAdded);
  }

  return (
    <form noValidate onSubmit={handleSubmit} className="space-y-4">
      <Field label="Experiment name" error={showErrors ? nameError : undefined}>
        {(control) => (
          <TextInput
            {...control}
            data-autofocus
            value={name}
            maxLength={120}
            onChange={(event) => setName(event.target.value)}
          />
        )}
      </Field>
      <Field label="Description" optional>
        {(control) => (
          <TextArea
            {...control}
            value={description}
            maxLength={500}
            onChange={(event) => setDescription(event.target.value)}
          />
        )}
      </Field>
      {failure && <InlineError>{failure}</InlineError>}
      <div className="flex justify-end gap-2 pt-2">
        <Button onClick={onCancel}>Cancel</Button>
        <Button type="submit" variant="primary" busy={saving}>
          Add experiment
        </Button>
      </div>
    </form>
  );
}

"use client";

import { Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/shared/button";
import { useToast } from "@/components/shared/toast";
import { routes } from "@/navigation/routes";
import { ProjectFormDialog } from "./project-form-dialog";

export function CreateProjectButton() {
  const [open, setOpen] = useState(false);
  const router = useRouter();
  const showToast = useToast();
  return (
    <>
      <Button variant="primary" onClick={() => setOpen(true)}>
        <Plus aria-hidden className="size-4" />
        Create New Project
      </Button>
      <ProjectFormDialog
        open={open}
        onClose={() => setOpen(false)}
        onSaved={(project) => {
          setOpen(false);
          showToast("Project created");
          router.push(routes.project(project.id));
        }}
      />
    </>
  );
}

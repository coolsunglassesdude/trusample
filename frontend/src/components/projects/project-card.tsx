import Link from "next/link";
import { StatusBadge } from "@/components/shared/badge";
import { Card } from "@/components/shared/card";
import { routes } from "@/navigation/routes";
import type { ProjectSummary } from "@/types";
import { formatRelative, pluralize } from "@/utils/format";
import { projectStatusLabels } from "@/utils/labels";

export function ProjectCard({ project }: { project: ProjectSummary }) {
  const status = projectStatusLabels[project.status];
  return (
    <Card className="relative flex h-full flex-col p-5 transition-colors focus-within:border-brand-accent hover:border-brand-accent">
      <div className="flex items-start justify-between gap-3">
        <h3 className="leading-snug font-bold break-words">
          {/* The link covers the card, so the whole surface opens the workspace. */}
          <Link href={routes.project(project.id)} className="after:absolute after:inset-0 after:rounded-xl">
            {project.name}
          </Link>
        </h3>
        <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
      </div>
      <p className="mt-1 text-xs font-semibold text-muted">{project.category}</p>
      <p className="mt-2 mb-4 line-clamp-2 text-muted">
        {project.description || "No description yet."}
      </p>
      <div className="mt-auto flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-line pt-3 text-[13px]">
        <span className="font-semibold">
          {pluralize(project.experimentCount, "experiment")}
          <span aria-hidden className="mx-1.5 text-gray-300">
            |
          </span>
          {pluralize(project.datasetCount, "dataset")}
        </span>
        <span className="text-muted">{formatRelative(project.lastActivityAt)}</span>
      </div>
    </Card>
  );
}

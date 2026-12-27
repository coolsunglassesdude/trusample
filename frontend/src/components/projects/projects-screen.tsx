"use client";

import { FolderKanban, SearchX } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { StatusBadge } from "@/components/shared/badge";
import { Button } from "@/components/shared/button";
import { type Column, DataTable } from "@/components/shared/data-table";
import { SearchInput, Select } from "@/components/shared/form";
import { PageHeader } from "@/components/shared/page-header";
import { EmptyState, ErrorState, LoadingRegion, Skeleton } from "@/components/shared/states";
import { parseOption, useQueryParams } from "@/hooks/use-query-params";
import { useResource } from "@/hooks/use-resource";
import { routes } from "@/navigation/routes";
import { services } from "@/services";
import { PROJECT_STATUSES, type ProjectSummary, RESEARCH_CATEGORIES } from "@/types";
import { formatRelative, pluralize } from "@/utils/format";
import { projectStatusLabels } from "@/utils/labels";
import { CreateProjectButton } from "./create-project-button";

const columns: Column<ProjectSummary>[] = [
  {
    id: "project",
    header: "Project",
    cell: (project) => (
      <div className="min-w-44">
        <Link href={routes.project(project.id)} className="font-bold hover:text-brand hover:underline">
          {project.name}
        </Link>
        <p className="line-clamp-1 max-w-md text-[13px] text-muted">
          {project.description || "No description yet."}
        </p>
      </div>
    ),
  },
  { id: "category", header: "Category", hideBelow: "lg", cell: (project) => project.category },
  {
    id: "status",
    header: "Status",
    cell: (project) => {
      const status = projectStatusLabels[project.status];
      return <StatusBadge tone={status.tone}>{status.label}</StatusBadge>;
    },
  },
  {
    id: "experiments",
    header: "Experiments",
    align: "right",
    hideBelow: "md",
    cell: (project) => project.experimentCount,
  },
  {
    id: "datasets",
    header: "Datasets",
    align: "right",
    hideBelow: "md",
    cell: (project) => project.datasetCount,
  },
  {
    id: "activity",
    header: "Last activity",
    hideBelow: "sm",
    cell: (project) => (
      <span className="whitespace-nowrap text-muted">{formatRelative(project.lastActivityAt)}</span>
    ),
  },
];

export function ProjectsScreen() {
  const projects = useResource("projects", () => services.projects.list());
  return (
    <>
      <PageHeader
        title="All Projects"
        description="Open a project to manage its experiments, methodology, datasets and validation runs."
        actions={<CreateProjectButton />}
      />
      {projects.status === "loading" && (
        <LoadingRegion label="Loading projects">
          <Skeleton className="h-10 max-w-md" />
          <Skeleton className="h-80" />
        </LoadingRegion>
      )}
      {projects.status === "error" && (
        <ErrorState error={projects.error} onRetry={projects.reload} />
      )}
      {projects.status === "ready" &&
        (projects.data.length === 0 ? (
          <EmptyState
            icon={FolderKanban}
            title="No projects yet"
            description="Create a project to start organising experiments and datasets."
          />
        ) : (
          <ProjectList projects={projects.data} />
        ))}
    </>
  );
}

function ProjectList({ projects }: { projects: ProjectSummary[] }) {
  const [params, setParams] = useQueryParams();
  // URL updates arrive in a transition, so the field keeps its own copy while typing.
  const [search, setSearch] = useState(params.get("q") ?? "");
  const status = parseOption(params.get("status"), PROJECT_STATUSES);
  const category = parseOption(params.get("category"), RESEARCH_CATEGORIES);

  const term = search.trim().toLowerCase();
  const visible = projects.filter(
    (project) =>
      (!term || `${project.name} ${project.description}`.toLowerCase().includes(term)) &&
      (!status || project.status === status) &&
      (!category || project.category === category),
  );
  const filtered = Boolean(term || status || category);

  function clearFilters() {
    setSearch("");
    setParams({ q: null, status: null, category: null });
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row">
        <SearchInput
          label="Search projects"
          placeholder="Search by name or description"
          value={search}
          onChange={(value) => {
            setSearch(value);
            setParams({ q: value.trim() || null });
          }}
          className="flex-1 sm:max-w-sm"
        />
        <Select
          aria-label="Filter by status"
          value={status ?? ""}
          onChange={(event) => setParams({ status: event.target.value || null })}
          options={[
            { value: "", label: "All statuses" },
            ...PROJECT_STATUSES.map((value) => ({
              value,
              label: projectStatusLabels[value].label,
            })),
          ]}
          className="sm:w-40"
        />
        <Select
          aria-label="Filter by category"
          value={category ?? ""}
          onChange={(event) => setParams({ category: event.target.value || null })}
          options={[
            { value: "", label: "All categories" },
            ...RESEARCH_CATEGORIES.map((value) => ({ value, label: value })),
          ]}
          className="sm:w-52"
        />
      </div>
      <p role="status" className="text-[13px] text-muted">
        {filtered
          ? `${visible.length} of ${pluralize(projects.length, "project")}`
          : pluralize(projects.length, "project")}
      </p>
      {visible.length === 0 ? (
        <EmptyState
          icon={SearchX}
          title="No matching projects"
          description="No project matches this search and these filters."
          action={<Button onClick={clearFilters}>Clear filters</Button>}
        />
      ) : (
        <DataTable
          caption="Research projects"
          columns={columns}
          rows={visible}
          rowKey={(project) => project.id}
        />
      )}
    </div>
  );
}

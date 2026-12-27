"use client";

import { useState } from "react";
import { useCurrentProject } from "@/components/layout/project-context";
import { ButtonLink } from "@/components/shared/button";
import { SearchInput, Select } from "@/components/shared/form";
import { PageHeader } from "@/components/shared/page-header";
import { StatStrip } from "@/components/shared/stat-strip";
import { ErrorState, LoadingRegion, Skeleton, StaleNotice } from "@/components/shared/states";
import { usePolling } from "@/hooks/use-polling";
import { parseOption, useQueryParams } from "@/hooks/use-query-params";
import { useResource } from "@/hooks/use-resource";
import { routes } from "@/navigation/routes";
import { services } from "@/services";
import {
  DOCUMENT_CATEGORIES,
  DOCUMENT_STATUSES,
  type DocumentSummary,
  type Experiment,
} from "@/types";
import { documentStatusLabels } from "@/utils/labels";
import { DocumentCategoryCard } from "./category-card";
import { DocumentPanel } from "./document-panel";

export function BrainScreen({ projectId }: { projectId: string }) {
  const { project } = useCurrentProject();
  const documents = useResource(`documents:${projectId}`, () =>
    services.documents.list(projectId),
  );
  const experiments = useResource(`experiments:${projectId}`, () =>
    services.projects.listExperiments(projectId),
  );
  const processing = documents.data?.some((document) => document.status === "processing");
  usePolling(processing ?? false, documents.reload);

  const error = documents.error ?? experiments.error;
  return (
    <>
      <PageHeader
        context={project.data?.name}
        title="Project Brain"
        description="The methodology your data is checked against, and the research that helps explain what the checks find."
      />
      {error && (
        <ErrorState
          error={error}
          onRetry={() => {
            documents.reload();
            experiments.reload();
          }}
          action={<ButtonLink href={routes.projects}>View All Projects</ButtonLink>}
        />
      )}
      {!error && (!documents.data || !experiments.data) && (
        <LoadingRegion label="Loading documents">
          <Skeleton className="h-24" />
          <div className="grid gap-6 lg:grid-cols-2">
            <Skeleton className="h-96" />
            <Skeleton className="h-96" />
          </div>
        </LoadingRegion>
      )}
      {!error && documents.data && experiments.data && (
        <div className="space-y-6">
          {documents.stale && <StaleNotice onRetry={documents.reload} />}
          <BrainContent
            projectId={projectId}
            documents={documents.data}
            experiments={experiments.data}
            onChanged={documents.reload}
          />
        </div>
      )}
    </>
  );
}

const WHOLE_PROJECT = "none";

interface BrainContentProps {
  projectId: string;
  documents: DocumentSummary[];
  experiments: Experiment[];
  onChanged: () => void;
}

function BrainContent({ projectId, documents, experiments, onChanged }: BrainContentProps) {
  const [params, setParams] = useQueryParams();
  // URL updates arrive in a transition, so the field keeps its own copy while typing.
  const [search, setSearch] = useState(params.get("q") ?? "");
  const status = parseOption(params.get("status"), DOCUMENT_STATUSES);
  const experiment = params.get("experiment");
  const selectedId = params.get("document");

  const term = search.trim().toLowerCase();
  const visible = documents.filter(
    (document) =>
      (!term || document.filename.toLowerCase().includes(term)) &&
      (!status || document.status === status) &&
      (!experiment || (document.experimentId ?? WHOLE_PROJECT) === experiment),
  );
  const inCategory = (category: DocumentSummary["category"]) =>
    documents.filter((document) => document.category === category);
  const methodology = inCategory("methodology");

  return (
    <>
      <StatStrip
        label="Project Brain statistics"
        stats={[
          { label: "Total documents", value: documents.length },
          { label: "Methodology", value: methodology.length },
          { label: "Research context", value: documents.length - methodology.length },
          {
            label: "Awaiting your review",
            value: methodology.filter((document) => document.status === "needs_review").length,
            hint: "Methodology only",
          },
        ]}
      />

      {documents.length > 0 && (
        <div className="flex flex-col gap-3 sm:flex-row">
          <SearchInput
            label="Search documents"
            placeholder="Search by filename"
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
              ...DOCUMENT_STATUSES.map((value) => ({
                value,
                label: documentStatusLabels[value].label,
              })),
            ]}
            className="sm:w-44"
          />
          <Select
            aria-label="Filter by experiment"
            value={experiment ?? ""}
            onChange={(event) => setParams({ experiment: event.target.value || null })}
            options={[
              { value: "", label: "All experiments" },
              { value: WHOLE_PROJECT, label: "Whole project" },
              ...experiments.map((item) => ({ value: item.id, label: item.name })),
            ]}
            className="sm:w-64"
          />
        </div>
      )}

      <div className="grid items-start gap-6 lg:grid-cols-2">
        {DOCUMENT_CATEGORIES.map((category) => (
          <DocumentCategoryCard
            key={category}
            projectId={projectId}
            category={category}
            experiments={experiments}
            total={inCategory(category).length}
            documents={visible.filter((document) => document.category === category)}
            onOpen={(documentId) => setParams({ document: documentId })}
            onChanged={onChanged}
          />
        ))}
      </div>

      <DocumentPanel
        projectId={projectId}
        documentId={selectedId}
        onClose={() => setParams({ document: null })}
        onChanged={onChanged}
      />
    </>
  );
}

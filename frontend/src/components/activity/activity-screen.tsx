"use client";

import { Activity } from "lucide-react";
import { Button } from "@/components/shared/button";
import { Card } from "@/components/shared/card";
import { Select } from "@/components/shared/form";
import { PageHeader } from "@/components/shared/page-header";
import { Pagination } from "@/components/shared/pagination";
import { EmptyState, ErrorState, LoadingRegion, Skeleton } from "@/components/shared/states";
import { parseOption, useQueryParams } from "@/hooks/use-query-params";
import { useResource } from "@/hooks/use-resource";
import { services } from "@/services";
import { ACTIVITY_TYPES } from "@/types";
import { activityLabels } from "@/utils/labels";
import { ActivityList } from "./activity-list";

const PAGE_SIZE = 15;

export function ActivityScreen() {
  const [params, setParams] = useQueryParams();
  const projectId = params.get("project") ?? undefined;
  const type = parseOption(params.get("type"), ACTIVITY_TYPES) ?? undefined;
  const page = Math.max(1, Math.floor(Number(params.get("page"))) || 1);

  const projects = useResource("projects", () => services.projects.list());
  const activity = useResource(`activity:${projectId}:${type}:${page}`, () =>
    services.activity.list({ projectId, type, page, pageSize: PAGE_SIZE }),
  );

  return (
    <>
      <PageHeader
        title="Recent Activity"
        description="Changes to projects, documents, datasets, validation runs and reports, newest first."
      />
      <div className="mb-4 flex flex-col gap-3 sm:flex-row">
        <Select
          aria-label="Filter by project"
          value={projectId ?? ""}
          onChange={(event) => setParams({ project: event.target.value || null, page: null })}
          options={[
            { value: "", label: "All projects" },
            ...(projects.data ?? []).map((project) => ({
              value: project.id,
              label: project.name,
            })),
          ]}
          className="sm:w-72"
        />
        <Select
          aria-label="Filter by activity type"
          value={type ?? ""}
          onChange={(event) => setParams({ type: event.target.value || null, page: null })}
          options={[
            { value: "", label: "All activity" },
            ...ACTIVITY_TYPES.map((value) => ({ value, label: activityLabels[value] })),
          ]}
          className="sm:w-52"
        />
      </div>

      {activity.status === "loading" && (
        <LoadingRegion label="Loading activity">
          <Skeleton className="h-96" />
        </LoadingRegion>
      )}
      {activity.status === "error" && (
        <ErrorState error={activity.error} onRetry={activity.reload} />
      )}
      {activity.status === "ready" &&
        (activity.data.items.length === 0 ? (
          <EmptyState
            icon={Activity}
            title={projectId || type ? "No matching activity" : "No activity yet"}
            description={
              projectId || type
                ? "Nothing has been recorded for these filters."
                : "Activity appears here once you create a project."
            }
            action={
              (projectId || type) && (
                <Button onClick={() => setParams({ project: null, type: null, page: null })}>
                  Clear filters
                </Button>
              )
            }
          />
        ) : (
          <div className="space-y-4">
            <Card className="p-5">
              <ActivityList events={activity.data.items} showProject />
            </Card>
            <Pagination
              page={page}
              pageSize={PAGE_SIZE}
              total={activity.data.total}
              onChange={(next) => setParams({ page: next === 1 ? null : String(next) })}
            />
          </div>
        ))}
    </>
  );
}

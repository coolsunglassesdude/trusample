"use client";

import { FolderKanban, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { ActivityList } from "@/components/activity/activity-list";
import { CreateProjectButton } from "@/components/projects/create-project-button";
import { ProjectCard } from "@/components/projects/project-card";
import { Section } from "@/components/shared/card";
import { PageHeader } from "@/components/shared/page-header";
import { StatStrip } from "@/components/shared/stat-strip";
import { EmptyState, ErrorState, LoadingRegion, Skeleton } from "@/components/shared/states";
import { RunTable } from "@/components/validation/run-table";
import { useResource } from "@/hooks/use-resource";
import { routes } from "@/navigation/routes";
import { type DashboardOverview, services } from "@/services";

export function DashboardScreen() {
  const overview = useResource("dashboard", () => services.dashboard.getOverview());
  const isFirstVisit = overview.data?.statistics.projects === 0;
  return (
    <>
      <PageHeader
        title={isFirstVisit ? "Welcome to TruSample" : "Welcome back"}
        description="Check research data against quality rules and your own verified methodology."
        actions={<CreateProjectButton />}
      />
      {overview.status === "loading" && <DashboardSkeleton />}
      {overview.status === "error" && (
        <ErrorState error={overview.error} onRetry={overview.reload} />
      )}
      {overview.status === "ready" &&
        (isFirstVisit ? (
          <EmptyState
            icon={FolderKanban}
            title="Start with a research project"
            description="Create a project, add its methodology and datasets, then run validation to see what needs your attention."
          />
        ) : (
          <DashboardContent overview={overview.data} />
        ))}
    </>
  );
}

function DashboardSkeleton() {
  return (
    <LoadingRegion label="Loading dashboard">
      <Skeleton className="h-24" />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <Skeleton className="h-96" />
        <Skeleton className="h-96" />
      </div>
    </LoadingRegion>
  );
}

const viewAllClass = "text-[13px] font-semibold text-brand hover:underline";

function DashboardContent({ overview }: { overview: DashboardOverview }) {
  const { statistics, recentProjects, recentActivity, recentRuns } = overview;
  return (
    <div className="space-y-8">
      <StatStrip
        label="Summary statistics"
        stats={[
          { label: "Total projects", value: statistics.projects },
          { label: "Total datasets", value: statistics.datasets },
          { label: "Validation runs", value: statistics.validationRuns },
          {
            label: "Issues requiring review",
            value: statistics.issuesRequiringReview,
            hint: "From latest runs",
          },
        ]}
      />
      <div className="grid items-start gap-8 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-8">
          <Section
            id="recent-projects"
            title="Recent projects"
            action={
              <Link href={routes.projects} className={viewAllClass}>
                View all projects
              </Link>
            }
          >
            <ul className="grid gap-4 md:grid-cols-2">
              {recentProjects.map((project) => (
                <li key={project.id} className="min-w-0">
                  <ProjectCard project={project} />
                </li>
              ))}
            </ul>
          </Section>
          <Section id="recent-runs" title="Recent validation runs">
            {recentRuns.length === 0 ? (
              <EmptyState
                icon={ShieldCheck}
                title="No validation runs yet"
                description="Runs appear here after you validate a dataset."
              />
            ) : (
              <RunTable runs={recentRuns} showProject />
            )}
          </Section>
        </div>
        <Section
          id="recent-activity"
          title="Recent activity"
          action={
            <Link href={routes.activity} className={viewAllClass}>
              View all activity
            </Link>
          }
        >
          <ActivityList events={recentActivity} showProject />
        </Section>
      </div>
    </div>
  );
}

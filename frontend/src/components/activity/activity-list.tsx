import {
  CircleAlert,
  Database,
  FileText,
  FileUp,
  FlaskConical,
  FolderPlus,
  type LucideIcon,
  Pencil,
  FileX,
  ShieldCheck,
  Sparkles,
  Stamp,
} from "lucide-react";
import Link from "next/link";
import { routes } from "@/navigation/routes";
import type { ActivityEvent, ActivityType } from "@/types";
import { cn } from "@/utils/cn";
import { formatDateTime, formatRelative } from "@/utils/format";
import { activityLabels } from "@/utils/labels";

const icons: Record<ActivityType, LucideIcon> = {
  project_created: FolderPlus,
  project_updated: Pencil,
  experiment_added: FlaskConical,
  document_uploaded: FileUp,
  document_deleted: FileX,
  methodology_verified: Stamp,
  dataset_registered: Database,
  validation_completed: ShieldCheck,
  validation_failed: CircleAlert,
  explanations_requested: Sparkles,
  report_generated: FileText,
};

interface ActivityListProps {
  events: ActivityEvent[];
  showProject?: boolean;
}

export function ActivityList({ events, showProject = false }: ActivityListProps) {
  return (
    <ol className="space-y-4">
      {events.map((event) => {
        const Icon = icons[event.type];
        const isProjectEvent = event.type.startsWith("project_");
        return (
          <li key={event.id} className="flex gap-3">
            <Icon
              aria-hidden
              className={cn(
                "mt-0.5 size-4 shrink-0",
                event.type === "validation_failed" ? "text-error" : "text-brand-accent",
              )}
            />
            <div className="min-w-0 flex-1">
              <p className="break-words">
                <span className="font-semibold">{activityLabels[event.type]}</span>
                {!isProjectEvent && <span className="text-muted">: {event.subject}</span>}
              </p>
              <p className="mt-0.5 text-xs text-muted">
                {showProject && (
                  <>
                    <Link
                      href={routes.project(event.projectId)}
                      className="font-semibold hover:text-brand hover:underline"
                    >
                      {event.projectName}
                    </Link>
                    {", "}
                  </>
                )}
                <time dateTime={event.occurredAt} title={formatDateTime(event.occurredAt)}>
                  {formatRelative(event.occurredAt)}
                </time>
              </p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

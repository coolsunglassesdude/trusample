"use client";

import { ArrowLeft, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Logo } from "@/components/shared/logo";
import { Skeleton } from "@/components/shared/states";
import {
  datasetHref,
  globalNav,
  projectNav,
  projectScreenHref,
  type ProjectScreen,
  reportsHref,
  routes,
  runHref,
  validationHref,
} from "@/navigation/routes";
import { cn } from "@/utils/cn";
import { useCurrentProject } from "./project-context";

interface SidebarProps {
  collapsed?: boolean;
  onNavigate?: () => void;
}

/** Shows global navigation, or project navigation when the URL is inside a project. */
export function Sidebar({ collapsed = false, onNavigate }: SidebarProps) {
  const { projectId } = useCurrentProject();
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Link
        href={routes.dashboard}
        onClick={onNavigate}
        aria-label="TruSample dashboard"
        className={cn(
          "flex h-14 shrink-0 items-center border-b border-line px-4",
          collapsed && "justify-center px-0",
        )}
      >
        <Logo symbolOnly={collapsed} className={collapsed ? "h-9" : "h-8"} />
      </Link>
      <div className="min-h-0 flex-1 overflow-y-auto p-3">
        {projectId ? (
          <ProjectNavigation projectId={projectId} collapsed={collapsed} onNavigate={onNavigate} />
        ) : (
          <GlobalNavigation collapsed={collapsed} onNavigate={onNavigate} />
        )}
      </div>
    </div>
  );
}

function GlobalNavigation({ collapsed, onNavigate }: SidebarProps) {
  const pathname = usePathname();
  return (
    <nav aria-label="Main">
      <ul className="space-y-0.5">
        {globalNav.map((item) => (
          <NavLink
            key={item.href}
            {...item}
            active={pathname === item.href}
            collapsed={collapsed}
            onNavigate={onNavigate}
          />
        ))}
      </ul>
    </nav>
  );
}

/**
 * Moving between Dataset Overview and Validation keeps the dataset version being worked on, and
 * moving between Validation, its results, the explanations and the reports keeps the run.
 * The link for the current screen stays plain, so it leads back to the screen's start.
 */
function useScreenHref(projectId: string) {
  const pathname = usePathname();
  const params = useSearchParams();
  const [, , , segment, record] = pathname.split("/");
  const version = params.get("version") ?? undefined;
  return (screen: ProjectScreen): string => {
    if (screen === "validation" && segment === "datasets" && record) {
      return validationHref(projectId, decodeURIComponent(record), version);
    }
    const chosen = params.get("dataset");
    if (screen === "datasets" && segment === "validation" && chosen) {
      return datasetHref(projectId, chosen, version);
    }
    if ((screen === "results" || screen === "explanations") && segment !== screen) {
      const openRun = segment === "validation" || segment === "reports" ? params.get("run") : record;
      if (openRun && segment !== "datasets") {
        return runHref(projectId, screen, decodeURIComponent(openRun));
      }
    }
    if (screen === "reports" && record && (segment === "results" || segment === "explanations")) {
      return reportsHref(projectId, decodeURIComponent(record));
    }
    return projectScreenHref(projectId, screen);
  };
}

function ProjectNavigation({
  projectId,
  collapsed,
  onNavigate,
}: SidebarProps & { projectId: string }) {
  const pathname = usePathname();
  const { project } = useCurrentProject();
  const screenHref = useScreenHref(projectId);
  return (
    <>
      <Link
        href={routes.projects}
        onClick={onNavigate}
        aria-label="Back to All Projects"
        title={collapsed ? "All Projects" : undefined}
        className={cn(
          "flex h-9 items-center gap-2 rounded-lg px-3 text-[13px] font-semibold text-muted hover:bg-subtle hover:text-ink",
          collapsed && "justify-center px-0",
        )}
      >
        <ArrowLeft aria-hidden className="size-4 shrink-0" />
        {!collapsed && "All Projects"}
      </Link>

      {!collapsed && (
        <div className="mt-2 mb-3 border-b border-line px-3 pb-4">
          {project.status === "loading" && <Skeleton className="h-10 rounded-md" />}
          {project.status === "ready" && (
            <>
              <p className="line-clamp-2 leading-snug font-bold break-words">{project.data.name}</p>
              <p className="mt-0.5 text-xs text-muted">{project.data.category}</p>
            </>
          )}
          {project.status === "error" && <p className="text-muted">Project unavailable</p>}
        </div>
      )}

      <nav aria-label="Project">
        <ul className={cn("space-y-0.5", collapsed && "mt-2 border-t border-line pt-2")}>
          {projectNav.map((item) => {
            const active = (pathname.split("/")[3] ?? "") === item.segment;
            return (
              <NavLink
                key={item.screen}
                label={item.label}
                icon={item.icon}
                href={screenHref(item.screen)}
                active={active}
                collapsed={collapsed}
                onNavigate={onNavigate}
              />
            );
          })}
        </ul>
      </nav>
    </>
  );
}

const itemClass = "flex h-9 items-center gap-2.5 rounded-lg px-3 font-semibold";

function NavLink({
  label,
  icon: Icon,
  href,
  active,
  collapsed,
  onNavigate,
}: SidebarProps & { label: string; icon: LucideIcon; href: string; active: boolean }) {
  return (
    <li>
      <Link
        href={href}
        onClick={onNavigate}
        aria-current={active ? "page" : undefined}
        aria-label={collapsed ? label : undefined}
        title={collapsed ? label : undefined}
        className={cn(
          itemClass,
          "transition-colors",
          collapsed && "justify-center px-0",
          active ? "bg-brand-soft text-brand" : "text-gray-600 hover:bg-subtle hover:text-ink",
        )}
      >
        <Icon aria-hidden className="size-[18px] shrink-0" strokeWidth={active ? 2.25 : 1.9} />
        {!collapsed && label}
      </Link>
    </li>
  );
}

"use client";

import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  globalNav,
  projectNav,
  projectScreenHref,
  type ProjectScreen,
  routes,
} from "@/navigation/routes";
import { useCurrentProject } from "./project-context";

/** Datasets have long internal IDs, so the trail names the kind. Runs are known by their ID. */
const recordLabels: Partial<Record<ProjectScreen, string>> = { datasets: "Dataset" };

interface Crumb {
  label: string;
  href?: string;
}

function useCrumbs(): Crumb[] {
  const pathname = usePathname();
  const { projectId, project } = useCurrentProject();

  if (pathname === routes.account) return [{ label: "Account" }];
  if (!projectId) {
    const item = globalNav.find((candidate) => candidate.href === pathname);
    return item ? [{ label: item.label }] : [];
  }

  const projectName = project.status === "ready" ? project.data.name : "Project";
  const [, , , segment, record] = pathname.split("/");
  const screen = segment && projectNav.find((item) => item.segment === segment);
  const crumbs: Crumb[] = [{ label: "All Projects", href: routes.projects }];
  if (screen) {
    crumbs.push({ label: projectName, href: routes.project(projectId) });
    crumbs.push({
      label: screen.label,
      href: record ? projectScreenHref(projectId, screen.screen) : undefined,
    });
    if (record) crumbs.push({ label: recordLabels[screen.screen] ?? decodeURIComponent(record) });
  } else {
    crumbs.push({ label: projectName });
  }
  return crumbs;
}

export function Breadcrumbs() {
  const crumbs = useCrumbs();
  return (
    <nav aria-label="Breadcrumb" className="min-w-0 flex-1">
      <ol className="flex min-w-0 items-center gap-1.5">
        {crumbs.map((crumb, index) => {
          const current = index === crumbs.length - 1;
          return (
            <li
              key={crumb.label}
              // On phones only the current location fits.
              className={current ? "flex min-w-0 items-center gap-1.5" : "hidden shrink-0 items-center gap-1.5 sm:flex"}
            >
              {index > 0 && (
                <ChevronRight aria-hidden className="hidden size-4 shrink-0 text-gray-400 sm:block" />
              )}
              {crumb.href && !current ? (
                <Link href={crumb.href} className="block max-w-56 truncate text-muted hover:text-ink">
                  {crumb.label}
                </Link>
              ) : (
                <span aria-current="page" className="truncate font-semibold">
                  {crumb.label}
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

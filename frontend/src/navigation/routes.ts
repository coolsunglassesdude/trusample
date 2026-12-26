import {
  Activity,
  Brain,
  FileText,
  FolderKanban,
  LayoutDashboard,
  LayoutGrid,
  ListChecks,
  type LucideIcon,
  ShieldCheck,
  Sparkles,
  Table2,
  Upload,
} from "lucide-react";

export const routes = {
  dashboard: "/dashboard",
  projects: "/projects",
  activity: "/activity",
  project: (projectId: string) => `/projects/${projectId}`,
  projectActivity: (projectId: string) => `/activity?project=${encodeURIComponent(projectId)}`,
};

export interface NavItem {
  label: string;
  icon: LucideIcon;
  href: string;
}

export const globalNav: NavItem[] = [
  { label: "Dashboard", icon: LayoutDashboard, href: routes.dashboard },
  { label: "All Projects", icon: FolderKanban, href: routes.projects },
  { label: "Recent Activity", icon: Activity, href: routes.activity },
];

export type ProjectScreen =
  | "overview"
  | "brain"
  | "uploads"
  | "datasets"
  | "validation"
  | "results"
  | "explanations"
  | "reports";

interface ProjectNavItem {
  screen: ProjectScreen;
  label: string;
  icon: LucideIcon;
  /** Path below /projects/[projectId]. */
  segment: string;
  /** False until the screen's milestone lands. Unbuilt screens are shown but not linked. */
  built: boolean;
}

export const projectNav: ProjectNavItem[] = [
  { screen: "overview", label: "Project Overview", icon: LayoutGrid, segment: "", built: true },
  { screen: "brain", label: "Project Brain", icon: Brain, segment: "brain", built: true },
  { screen: "uploads", label: "Data Upload", icon: Upload, segment: "uploads", built: true },
  { screen: "datasets", label: "Dataset Overview", icon: Table2, segment: "datasets", built: true },
  { screen: "validation", label: "Validation", icon: ShieldCheck, segment: "validation", built: true },
  { screen: "results", label: "Validation Results", icon: ListChecks, segment: "results", built: true },
  { screen: "explanations", label: "AI Explanations", icon: Sparkles, segment: "explanations", built: true },
  { screen: "reports", label: "Reports & History", icon: FileText, segment: "reports", built: false },
];

/** The link to a project screen, or null while that screen is not built. */
export function projectScreenHref(
  projectId: string,
  screen: ProjectScreen,
  ...path: string[]
): string | null {
  const item = projectNav.find((candidate) => candidate.screen === screen);
  if (!item?.built) return null;
  return [routes.project(projectId), item.segment, ...path].filter(Boolean).join("/");
}

/** Dataset Overview for one version, or for the latest when no version is given. */
export function datasetHref(projectId: string, datasetId: string, version?: number | string) {
  const href = projectScreenHref(projectId, "datasets", encodeURIComponent(datasetId));
  return href && version ? `${href}?version=${version}` : href;
}

export function validationHref(projectId: string, datasetId: string, version?: number | string) {
  const href = projectScreenHref(projectId, "validation");
  if (!href) return null;
  const query = new URLSearchParams({ dataset: datasetId });
  if (version) query.set("version", String(version));
  return `${href}?${query}`;
}

/** Validation Results or AI Explanations for one run, opened at a finding when one is given. */
export function runHref(
  projectId: string,
  screen: "results" | "explanations",
  runId: string,
  findingId?: string,
) {
  const href = projectScreenHref(projectId, screen, encodeURIComponent(runId));
  return href && findingId ? `${href}?finding=${encodeURIComponent(findingId)}` : href;
}

export function documentHref(projectId: string, documentId: string) {
  const href = projectScreenHref(projectId, "brain");
  return href && `${href}?document=${encodeURIComponent(documentId)}`;
}

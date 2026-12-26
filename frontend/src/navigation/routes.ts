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
  { screen: "brain", label: "Project Brain", icon: Brain, segment: "brain", built: false },
  { screen: "uploads", label: "Data Upload", icon: Upload, segment: "uploads", built: false },
  { screen: "datasets", label: "Dataset Overview", icon: Table2, segment: "datasets", built: false },
  { screen: "validation", label: "Validation", icon: ShieldCheck, segment: "validation", built: false },
  { screen: "results", label: "Validation Results", icon: ListChecks, segment: "results", built: false },
  { screen: "explanations", label: "AI Explanations", icon: Sparkles, segment: "explanations", built: false },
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

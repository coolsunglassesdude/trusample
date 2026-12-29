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
  home: "/",
  dashboard: "/dashboard",
  projects: "/projects",
  activity: "/activity",
  account: "/account",
  signIn: "/sign-in",
  signUp: "/sign-up",
  forgotPassword: "/forgot-password",
  /** Emailed links open these two, with a key behind "#". The backend knows both addresses. */
  verifyEmail: "/verify-email",
  resetPassword: "/reset-password",
  privacy: "/privacy",
  terms: "/terms",
  /** Starts or continues Demo Mode, then opens the dashboard. */
  demo: "/demo",
  demoExit: "/demo/exit",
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
}

export const projectNav: ProjectNavItem[] = [
  { screen: "overview", label: "Project Overview", icon: LayoutGrid, segment: "" },
  { screen: "brain", label: "Project Brain", icon: Brain, segment: "brain" },
  { screen: "uploads", label: "Data Upload", icon: Upload, segment: "uploads" },
  { screen: "datasets", label: "Dataset Overview", icon: Table2, segment: "datasets" },
  { screen: "validation", label: "Validation", icon: ShieldCheck, segment: "validation" },
  { screen: "results", label: "Validation Results", icon: ListChecks, segment: "results" },
  { screen: "explanations", label: "AI Explanations", icon: Sparkles, segment: "explanations" },
  { screen: "reports", label: "Reports & History", icon: FileText, segment: "reports" },
];

export function projectScreenHref(projectId: string, screen: ProjectScreen, ...path: string[]) {
  const segment = projectNav.find((item) => item.screen === screen)?.segment;
  return [routes.project(projectId), segment, ...path].filter(Boolean).join("/");
}

/** Dataset Overview for one version, or for the latest when no version is given. */
export function datasetHref(projectId: string, datasetId: string, version?: number | string) {
  const href = projectScreenHref(projectId, "datasets", encodeURIComponent(datasetId));
  return version ? `${href}?version=${version}` : href;
}

export function validationHref(projectId: string, datasetId: string, version?: number | string) {
  const href = projectScreenHref(projectId, "validation");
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
  return findingId ? `${href}?finding=${encodeURIComponent(findingId)}` : href;
}

export function documentHref(projectId: string, documentId: string) {
  return `${projectScreenHref(projectId, "brain")}?document=${encodeURIComponent(documentId)}`;
}

/** Generated Reports, limited to one run when it is given. */
export function reportsHref(projectId: string, runId?: string) {
  const query = new URLSearchParams({ tab: "reports" });
  if (runId) query.set("run", runId);
  return `${projectScreenHref(projectId, "reports")}?${query}`;
}

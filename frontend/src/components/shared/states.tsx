import { CircleAlert, type LucideIcon, RotateCw } from "lucide-react";
import type { ReactNode } from "react";
import { routes } from "@/navigation/routes";
import type { ServiceError } from "@/services";
import { cn } from "@/utils/cn";
import { Button, ButtonLink } from "./button";

interface EmptyStateProps {
  icon: LucideIcon;
  title: string;
  description: string;
  action?: ReactNode;
}

export function EmptyState({ icon: Icon, title, description, action }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center rounded-xl border border-dashed border-gray-300 px-6 py-10 text-center">
      <Icon aria-hidden className="size-6 text-brand-accent" strokeWidth={1.75} />
      <h3 className="mt-3 font-bold">{title}</h3>
      <p className="mt-1 max-w-md text-muted">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

const errorTitles: Record<ServiceError["code"], string> = {
  not_found: "Not found",
  unauthenticated: "Sign in to continue",
  forbidden: "You do not have access",
  invalid: "This request was not valid",
  unavailable: "Could not load this page",
  unknown: "Could not load this page",
};

interface ErrorStateProps {
  error: ServiceError;
  onRetry?: () => void;
  /** An alternative way forward, such as a link back to a list. */
  action?: ReactNode;
}

export function ErrorState({ error, onRetry, action }: ErrorStateProps) {
  const canRetry = onRetry && (error.code === "unavailable" || error.code === "unknown");
  const next =
    error.code === "unauthenticated" ? (
      <ButtonLink href={routes.signIn} variant="primary">
        Sign In
      </ButtonLink>
    ) : (
      action
    );
  return (
    <div
      role="alert"
      className="flex flex-col items-center rounded-xl border border-error-line bg-error-soft px-6 py-10 text-center"
    >
      <CircleAlert aria-hidden className="size-6 text-error" strokeWidth={1.75} />
      <h2 className="mt-3 font-bold">{errorTitles[error.code]}</h2>
      <p className="mt-1 max-w-md text-gray-600">{error.message}</p>
      {(canRetry || next) && (
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          {canRetry && (
            <Button onClick={onRetry}>
              <RotateCw aria-hidden className="size-4" />
              Try again
            </Button>
          )}
          {next}
        </div>
      )}
    </div>
  );
}

/** Inline failure message for forms and dialogs, where the user's input stays in place. */
export function InlineError({ children }: { children: ReactNode }) {
  return (
    <p
      role="alert"
      className="flex items-start gap-2 rounded-lg border border-error-line bg-error-soft px-3 py-2 text-error"
    >
      <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
      {children}
    </p>
  );
}

/** Shown above data that could not be refreshed, so nobody mistakes it for current. */
export function StaleNotice({ onRetry }: { onRetry: () => void }) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-warning-line bg-warning-soft px-3 py-2 text-warning"
    >
      Could not refresh. This may be out of date.
      <Button size="sm" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div aria-hidden className={cn("rounded-xl bg-gray-100 motion-safe:animate-pulse", className)} />
  );
}

/** Wraps skeletons so assistive technology hears one message instead of silence. */
export function LoadingRegion({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div role="status" className="space-y-6">
      <span className="sr-only">{label}</span>
      {children}
    </div>
  );
}

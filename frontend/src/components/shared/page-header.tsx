import type { ReactNode } from "react";

interface PageHeaderProps {
  title: string;
  /** The record this screen belongs to, such as the project name. */
  context?: string;
  description?: ReactNode;
  /** Badges shown beside the title. */
  status?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
}

export function PageHeader({ title, context, description, status, actions, children }: PageHeaderProps) {
  return (
    <header className="mb-6 flex flex-col gap-4 sm:flex-row sm:flex-wrap sm:items-start sm:justify-between">
      {/* The actions move below when less than 24rem would be left for the text. */}
      <div className="min-w-0 sm:grow sm:basis-96">
        {context && <p className="mb-1 text-[13px] font-semibold text-brand">{context}</p>}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <h1 className="text-2xl font-extrabold tracking-tight text-balance break-words">
            {title}
          </h1>
          {status}
        </div>
        {description && <p className="mt-1.5 max-w-2xl text-pretty text-muted">{description}</p>}
        {children}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

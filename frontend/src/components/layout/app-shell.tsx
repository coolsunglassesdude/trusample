"use client";

import { CircleUser, Menu, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { DemoControls } from "@/components/demo/demo-controls";
import { Walkthrough } from "@/components/demo/walkthrough";
import { ButtonLink, IconButton } from "@/components/shared/button";
import { SidePanel } from "@/components/shared/dialog";
import { ToastProvider } from "@/components/shared/toast";
import { useDemoMode } from "@/hooks/use-demo-mode";
import { useStoredFlag } from "@/hooks/use-stored-flag";
import { routes } from "@/navigation/routes";
import { cn } from "@/utils/cn";
import { Breadcrumbs } from "./breadcrumbs";
import { ProjectProvider } from "./project-context";
import { Sidebar } from "./sidebar";
import { SignOutButton } from "./sign-out-button";

export function AppShell({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useStoredFlag("trusample.sidebarCollapsed");
  const [menuOpen, setMenuOpen] = useState(false);
  const demo = useDemoMode();
  const CollapseIcon = collapsed ? PanelLeftOpen : PanelLeftClose;

  return (
    <ProjectProvider>
      <ToastProvider>
        <a
          href="#main"
          className="sr-only z-50 rounded-lg bg-brand font-semibold text-white focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:px-4 focus:py-2"
        >
          Skip to content
        </a>
        <div className="flex min-h-dvh">
          <aside
            className={cn(
              "sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-line bg-white lg:flex",
              collapsed ? "w-16" : "w-60",
            )}
          >
            <Sidebar collapsed={collapsed} />
          </aside>

          <SidePanel
            open={menuOpen}
            onClose={() => setMenuOpen(false)}
            side="left"
            label="Navigation"
          >
            <IconButton
              label="Close navigation"
              onClick={() => setMenuOpen(false)}
              className="absolute top-2.5 right-2.5"
            >
              <X aria-hidden className="size-5" />
            </IconButton>
            <Sidebar onNavigate={() => setMenuOpen(false)} />
          </SidePanel>

          <div className="flex min-w-0 flex-1 flex-col">
            <div className="sticky top-0 z-20 flex h-14 items-center gap-2 border-b border-line bg-white px-3 sm:px-5">
              <IconButton
                label="Open navigation"
                onClick={() => setMenuOpen(true)}
                className="lg:hidden"
              >
                <Menu aria-hidden className="size-5" />
              </IconButton>
              <IconButton
                label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
                aria-expanded={!collapsed}
                onClick={() => setCollapsed(!collapsed)}
                className="max-lg:hidden"
              >
                <CollapseIcon aria-hidden className="size-[18px]" />
              </IconButton>
              <Breadcrumbs />
              {demo === true && <DemoControls />}
              {demo === false && (
                <>
                  <ButtonLink href={routes.account} size="sm" variant="ghost">
                    <CircleUser aria-hidden className="size-4 max-sm:hidden" />
                    Account
                  </ButtonLink>
                  <SignOutButton />
                </>
              )}
            </div>
            <main id="main" tabIndex={-1} className="flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
              <div className="mx-auto max-w-7xl">{children}</div>
            </main>
            <footer className="flex flex-wrap gap-x-5 gap-y-1 border-t border-line px-4 py-3 text-[13px] text-muted sm:px-6 lg:px-8">
              <Link href={routes.privacy} className="hover:text-ink">
                Privacy Policy
              </Link>
              <Link href={routes.terms} className="hover:text-ink">
                Terms of Service
              </Link>
            </footer>
            {demo === true && <Walkthrough />}
          </div>
        </div>
      </ToastProvider>
    </ProjectProvider>
  );
}

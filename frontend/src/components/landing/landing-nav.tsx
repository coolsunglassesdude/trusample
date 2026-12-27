"use client";

import { Menu, X } from "lucide-react";
import Link from "next/link";
import { type KeyboardEvent, useRef, useState, useSyncExternalStore } from "react";
import { ButtonLink, IconButton } from "@/components/shared/button";
import { Logo } from "@/components/shared/logo";
import { routes } from "@/navigation/routes";
import { cn } from "@/utils/cn";
import { sectionLinks } from "./landing-links";

function subscribeToScroll(onChange: () => void) {
  window.addEventListener("scroll", onChange, { passive: true });
  return () => window.removeEventListener("scroll", onChange);
}

function useScrolled(): boolean {
  return useSyncExternalStore(
    subscribeToScroll,
    () => window.scrollY > 8,
    () => false,
  );
}

export function LandingNav() {
  const scrolled = useScrolled();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const closeMenu = () => setMenuOpen(false);

  function handleKeyDown(event: KeyboardEvent) {
    if (event.key !== "Escape" || !menuOpen) return;
    closeMenu();
    menuButton.current?.focus();
  }

  return (
    <header
      onKeyDown={handleKeyDown}
      className={cn(
        "sticky top-0 z-30 transition-[background-color,box-shadow] duration-300 motion-reduce:transition-none",
        scrolled || menuOpen ? "bg-white shadow-md shadow-brand/5" : "bg-transparent",
      )}
    >
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-6 px-5 sm:px-8">
        <Link href={routes.home} aria-label="TruSample home" onClick={closeMenu}>
          <Logo className="h-9" />
        </Link>

        <nav aria-label="Main" className="hidden items-center gap-8 lg:flex">
          <ul className="flex items-center gap-8">
            {sectionLinks.map(({ id, label }) => (
              <li key={id}>
                <a href={`#${id}`} className="font-semibold transition-colors hover:text-brand">
                  {label}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <div className="flex items-center gap-2">
          <ButtonLink href={routes.signIn} variant="ghost" className="max-lg:hidden">
            Sign In
          </ButtonLink>
          <ButtonLink href={routes.signUp} variant="primary" className="max-sm:hidden">
            Get Started
          </ButtonLink>
          <IconButton
            ref={menuButton}
            label={menuOpen ? "Close menu" : "Open menu"}
            aria-expanded={menuOpen}
            aria-controls="landing-menu"
            onClick={() => setMenuOpen(!menuOpen)}
            className="lg:hidden"
          >
            <span aria-hidden className="grid *:[grid-area:1/1]">
              <Menu
                className={cn(
                  "size-6 transition duration-300 motion-reduce:transition-none",
                  menuOpen && "rotate-90 opacity-0",
                )}
              />
              <X
                className={cn(
                  "size-6 transition duration-300 motion-reduce:transition-none",
                  !menuOpen && "-rotate-90 opacity-0",
                )}
              />
            </span>
          </IconButton>
        </div>
      </div>

      <div
        id="landing-menu"
        inert={!menuOpen}
        className={cn(
          "absolute inset-x-0 top-full grid bg-white shadow-lg shadow-brand/5 transition-[grid-template-rows,visibility] duration-300 ease-out motion-reduce:transition-none lg:hidden",
          menuOpen ? "grid-rows-[1fr]" : "invisible grid-rows-[0fr]",
        )}
      >
        <nav aria-label="Menu" className="max-h-[calc(100dvh-4rem)] overflow-y-auto">
          <ul className="border-t border-line px-5 pt-3 sm:px-8">
            {sectionLinks.map(({ id, label }) => (
              <li key={id}>
                <a
                  href={`#${id}`}
                  onClick={closeMenu}
                  className="block rounded-lg py-3 text-base font-semibold hover:text-brand"
                >
                  {label}
                </a>
              </li>
            ))}
          </ul>
          <div className="grid grid-cols-2 gap-3 px-5 pt-3 pb-6 sm:px-8">
            <ButtonLink href={routes.signIn} size="lg">
              Sign In
            </ButtonLink>
            <ButtonLink href={routes.signUp} variant="primary" size="lg">
              Get Started
            </ButtonLink>
          </div>
        </nav>
      </div>
    </header>
  );
}

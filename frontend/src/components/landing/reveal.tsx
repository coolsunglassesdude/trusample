"use client";

import { type ReactNode, useEffect, useRef } from "react";
import { cn } from "@/utils/cn";
import { delay } from "./delay";

interface RevealProps {
  as?: "div" | "li";
  /** Position in a row. Later items follow a little after earlier ones. */
  index?: number;
  className?: string;
  children: ReactNode;
}

/** Brings its content in once, when it first scrolls into view. */
export function Reveal({ as: Tag = "div", index = 0, className, children }: RevealProps) {
  const element = useRef<HTMLElement>(null);

  useEffect(() => {
    const target = element.current;
    if (!target) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        target.dataset.shown = "";
        observer.disconnect();
      },
      { threshold: 0.15 },
    );
    observer.observe(target);
    return () => observer.disconnect();
  }, []);

  return (
    <Tag
      ref={(node: HTMLElement | null) => {
        element.current = node;
      }}
      style={delay(index * 140)}
      className={cn("landing-reveal", className)}
    >
      {children}
    </Tag>
  );
}

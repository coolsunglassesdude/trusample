import type { CSSProperties } from "react";
import { cn } from "@/utils/cn";

/** Out from the left end and back, so a point can travel along it. */
const ORBIT = "M-290 0a290 112 0 1 1 580 0a290 112 0 1 1-580 0";

const orbits = [
  { angle: 90, period: "34s", start: "-9s" },
  { angle: 28, period: "28s", start: "-20s" },
  { angle: -28, period: "40s", start: "-31s" },
];

/** The atom of the TruSample symbol, drawn large and faint. Colour comes from `className`. */
export function Orbits({ className }: { className?: string }) {
  return (
    <svg
      aria-hidden
      viewBox="-300 -300 600 600"
      fill="none"
      className={cn("pointer-events-none", className)}
    >
      {orbits.map(({ angle, period, start }) => (
        <g key={angle} transform={`rotate(${angle})`}>
          <path d={ORBIT} stroke="currentColor" strokeWidth="1.5" />
          <circle
            r="6"
            fill="currentColor"
            className="landing-electron"
            style={
              {
                offsetPath: `path("${ORBIT}")`,
                animationDelay: start,
                "--period": period,
              } as CSSProperties
            }
          />
        </g>
      ))}
    </svg>
  );
}

import type { CSSProperties } from "react";

/** Read by the animations in landing.css. */
export function delay(milliseconds: number): CSSProperties {
  return { "--delay": `${milliseconds}ms` } as CSSProperties;
}

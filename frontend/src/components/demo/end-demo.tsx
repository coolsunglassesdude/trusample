"use client";

import { useEffect } from "react";
import { demoMode } from "@/services";

/** Ends the demo on the account screens, so signing in always leads to the real application. */
export function EndDemo() {
  useEffect(() => demoMode.exit(), []);
  return null;
}

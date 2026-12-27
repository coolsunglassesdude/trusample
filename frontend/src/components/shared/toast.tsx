"use client";

import { CircleCheck } from "lucide-react";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";

const VISIBLE_MS = 4500;

const ToastContext = createContext<(message: string) => void>(() => {});

/** Confirms a completed action. Failures stay next to the control that caused them. */
export function useToast() {
  return useContext(ToastContext);
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ id: number; message: string } | null>(null);

  const show = useCallback((message: string) => {
    setToast((current) => ({ id: (current?.id ?? 0) + 1, message }));
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), VISIBLE_MS);
    return () => clearTimeout(timer);
  }, [toast]);

  return (
    <ToastContext value={show}>
      {children}
      <div
        role="status"
        className="pointer-events-none fixed inset-x-4 bottom-[calc(1rem+var(--walkthrough-height,0px))] z-50 flex justify-center sm:justify-end"
      >
        {toast && (
          <p
            key={toast.id}
            className="flex items-center gap-2 rounded-lg bg-ink px-4 py-3 font-semibold text-white shadow-lg"
          >
            <CircleCheck aria-hidden className="size-4 shrink-0 text-green-400" />
            {toast.message}
          </p>
        )}
      </div>
    </ToastContext>
  );
}

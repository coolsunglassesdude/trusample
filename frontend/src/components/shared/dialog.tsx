"use client";

import { X } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef } from "react";
import { cn } from "@/utils/cn";
import { Button, IconButton } from "./button";
import { InlineError } from "./states";

type Placement = "center" | "left" | "right" | "rightWide";

const placements: Record<Placement, string> = {
  center: "m-auto w-[calc(100%-2rem)] max-w-lg max-h-[calc(100dvh-2rem)] rounded-xl",
  left: "mr-auto h-dvh max-h-dvh w-72 max-w-[85vw]",
  right: "ml-auto h-dvh max-h-dvh w-full max-w-lg",
  rightWide: "ml-auto h-dvh max-h-dvh w-full max-w-4xl",
};

interface OverlayProps {
  open: boolean;
  onClose: () => void;
  placement: Placement;
  label?: string;
  labelledBy?: string;
  children: ReactNode;
}

/**
 * Built on the native dialog element, which supplies focus trapping, Escape and
 * an inert background. Mark the control to focus first with `data-autofocus`.
 */
function Overlay({ open, onClose, placement, label, labelledBy, children }: OverlayProps) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
      dialog.querySelector<HTMLElement>("[data-autofocus]")?.focus();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-label={label}
      aria-labelledby={labelledBy}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      className={cn(
        "flex-col overflow-hidden bg-white p-0 text-ink shadow-xl backdrop:bg-gray-900/40 open:flex",
        placements[placement],
      )}
    >
      {/* Unmounting on close resets any form state inside. */}
      {open && children}
    </dialog>
  );
}

interface PanelProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: ReactNode;
  children?: ReactNode;
}

export function Modal({ open, onClose, title, description, children }: PanelProps) {
  const titleId = useId();
  return (
    <Overlay open={open} onClose={onClose} placement="center" labelledBy={titleId}>
      <div className="flex items-start justify-between gap-4 px-6 pt-5">
        <div>
          <h2 id={titleId} className="text-lg font-bold">
            {title}
          </h2>
          {description && <p className="mt-1 text-muted">{description}</p>}
        </div>
        <IconButton label="Close" onClick={onClose} className="-mt-1 -mr-2">
          <X aria-hidden className="size-5" />
        </IconButton>
      </div>
      <div className="overflow-y-auto px-6 pt-4 pb-6">{children}</div>
    </Overlay>
  );
}

/** Slides over the page edge. Used for mobile navigation. */
export function SidePanel({
  open,
  onClose,
  side,
  label,
  children,
}: {
  open: boolean;
  onClose: () => void;
  side: "left" | "right";
  label: string;
  children: ReactNode;
}) {
  return (
    <Overlay open={open} onClose={onClose} placement={side} label={label}>
      {children}
    </Overlay>
  );
}

interface DetailPanelProps extends PanelProps {
  /** Actions that stay visible while the content scrolls. */
  footer?: ReactNode;
  /** For tables that need more room. */
  wide?: boolean;
}

/** Shows one record in full beside the list it came from. */
export function DetailPanel({
  open,
  onClose,
  title,
  description,
  footer,
  wide,
  children,
}: DetailPanelProps) {
  const titleId = useId();
  return (
    <Overlay
      open={open}
      onClose={onClose}
      placement={wide ? "rightWide" : "right"}
      labelledBy={titleId}
    >
      <div className="flex items-start justify-between gap-4 border-b border-line px-6 py-4">
        <div className="min-w-0">
          <h2 id={titleId} className="text-lg leading-snug font-bold break-words">
            {title}
          </h2>
          {description && <div className="mt-1.5">{description}</div>}
        </div>
        <IconButton label="Close" onClick={onClose} className="-mr-2">
          <X aria-hidden className="size-5" />
        </IconButton>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">{children}</div>
      {footer && <div className="border-t border-line px-6 py-4">{footer}</div>}
    </Overlay>
  );
}

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  /** State what will be lost and whether it can be undone. */
  description: string;
  confirmLabel: string;
  /** Use "primary" when nothing is destroyed. */
  variant?: "danger" | "primary";
  busy?: boolean;
  error?: string | null;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  variant = "danger",
  busy,
  error,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  return (
    <Modal open={open} onClose={onCancel} title={title} description={description}>
      {error && (
        <div className="mb-4">
          <InlineError>{error}</InlineError>
        </div>
      )}
      <div className="flex justify-end gap-2">
        <Button data-autofocus onClick={onCancel}>
          Cancel
        </Button>
        <Button variant={variant} busy={busy} onClick={onConfirm}>
          {confirmLabel}
        </Button>
      </div>
    </Modal>
  );
}

"use client";

import { ArrowRight, CircleCheck, LoaderCircle, X } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useRef } from "react";
import { Button, IconButton } from "@/components/shared/button";
import { useToast } from "@/components/shared/toast";
import { usePolling } from "@/hooks/use-polling";
import { useResource } from "@/hooks/use-resource";
import { useWalkthroughPosition } from "@/hooks/use-walkthrough-position";
import { cn } from "@/utils/cn";
import { walkthroughSteps as steps } from "./walkthrough-steps";

const HEIGHT = "--walkthrough-height";
/** The sticky page header and some space for the outline. */
const HEADER_PX = 72;
const FOLLOW_MS = 3000;

/**
 * Guides visitors of the demo through the existing screens. It only points and reads: every
 * action is the visitor's own, on the real control.
 */
export function Walkthrough() {
  const [{ step, open }, setPosition] = useWalkthroughPosition();
  const router = useRouter();
  const showToast = useToast();
  if (!open) return null;

  function hide(at: number) {
    setPosition({ step: at, open: false });
    showToast("Walkthrough hidden. Choose DEMO MODE to bring it back.");
  }

  function move(next: number, runId?: string) {
    setPosition({ step: next, open: true });
    const href = steps.at(next - 1)?.href(runId);
    if (next > 0 && next <= steps.length && href) router.push(href);
  }

  if (step > 0 && step <= steps.length) {
    return (
      <Dock>
        <CurrentStep number={step} onMove={move} onHide={() => hide(step)} />
      </Dock>
    );
  }
  const finished = step > steps.length;
  return (
    <Dock>
      <Message
        label="Guided walkthrough"
        title={finished ? "That is the whole path" : "Welcome to the demo"}
        text={
          finished
            ? "This is how a dataset gets from its methodology to a PDF report. Everything stays open for you to explore."
            : `Start at the Dashboard, then follow one sample dataset from its methodology to a PDF report, in ${steps.length} steps.`
        }
      />
      <div className="flex flex-wrap items-center gap-2">
        {finished ? (
          <Button size="sm" variant="primary" onClick={() => hide(0)}>
            Keep exploring
          </Button>
        ) : (
          <>
            <Button size="sm" variant="ghost" onClick={() => hide(0)}>
              Explore on my own
            </Button>
            <Button size="sm" variant="primary" onClick={() => move(1)}>
              Start walkthrough
              <ArrowRight aria-hidden className="size-4" />
            </Button>
          </>
        )}
      </div>
    </Dock>
  );
}

/** Stays at the bottom of the window. Sticky controls and messages keep clear of its height. */
function Dock({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    const dock = ref.current;
    if (!dock) return;
    const root = document.documentElement;
    const observer = new ResizeObserver(() =>
      root.style.setProperty(HEIGHT, `${dock.offsetHeight}px`),
    );
    observer.observe(dock);
    return () => {
      observer.disconnect();
      root.style.removeProperty(HEIGHT);
    };
  }, []);
  return (
    <aside
      ref={ref}
      aria-label="Guided walkthrough"
      // The white shadow covers a line of the page that rounding can leave below the dock.
      className="sticky bottom-0 z-20 border-t-2 border-brand-accent bg-white px-4 py-3 shadow-[0_4px_0_white,0_-4px_16px_rgb(0_0_0/0.06)] sm:px-6 lg:px-8"
    >
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-x-6 gap-y-2.5">
        {children}
      </div>
    </aside>
  );
}

interface MessageProps {
  label: string;
  title: string;
  text: string;
  icon?: ReactNode;
  children?: ReactNode;
}

function Message({ label, title, text, icon, children }: MessageProps) {
  return (
    <div className="min-w-0 flex-1 basis-72">
      <div className="flex items-center gap-3">
        <p className="text-xs font-semibold text-muted">{label}</p>
        {children}
      </div>
      <div role="status">
        <p className="mt-0.5 flex items-center gap-1.5 font-bold">
          {icon}
          {title}
        </p>
        <p className="text-[13px]">{text}</p>
      </div>
    </div>
  );
}

interface CurrentStepProps {
  /** Counted from 1. */
  number: number;
  onMove: (next: number, runId?: string) => void;
  onHide: () => void;
}

function CurrentStep({ number, onMove, onHide }: CurrentStepProps) {
  const router = useRouter();
  const step = steps[number - 1];
  const progress = useResource(step.load ? `walkthrough:${number}` : null, async () =>
    step.load?.(),
  );
  const status = progress.data?.status ?? "todo";
  const canContinue = status === "done" || !step.load;
  const runId = progress.data?.runId;
  const href = step.href(runId);
  const target = progress.data?.target ?? step.target;
  usePolling(progress.data !== undefined && status !== "done", progress.reload);
  useReveal(target, href);

  function show() {
    const element = document.querySelector<HTMLElement>(target);
    if (!element || !isShowing(href)) {
      router.push(href);
      return;
    }
    reveal(element);
    const control = element.matches("button") ? element : element.querySelector("button");
    control?.focus({ preventScroll: true });
  }

  let text = progress.data?.text ?? step.text[status] ?? step.text.todo;
  // Stale means that a later read failed, such as after the visitor deleted the sample document.
  if (progress.error || progress.stale) {
    text =
      "The sample records of this step are gone. Choose DEMO MODE, then Reset Demo, to start again.";
  }

  return (
    <>
      {status === "todo" && (
        <style>{`:is(${target}):not(:focus-visible) { outline: 3px solid var(--color-brand-accent); outline-offset: 5px; border-radius: 0.5rem; }`}</style>
      )}
      <Message
        label={`Walkthrough, step ${number} of ${steps.length}`}
        title={step.title}
        text={text}
        icon={
          <>
            {status === "done" && (
              <>
                <CircleCheck aria-hidden className="size-4 shrink-0 text-brand-accent" />
                <span className="sr-only">Done:</span>
              </>
            )}
            {status === "working" && (
              <LoaderCircle
                aria-hidden
                className="size-4 shrink-0 text-info motion-safe:animate-spin"
              />
            )}
          </>
        }
      >
        <span aria-hidden className="flex gap-1">
          {steps.map(({ title }, index) => (
            <span
              key={title}
              className={cn(
                "h-1.5 w-5 rounded-full max-sm:w-3",
                index < number - (status === "done" ? 0 : 1) ? "bg-brand-accent" : "bg-line",
              )}
            />
          ))}
        </span>
      </Message>
      <div className="flex flex-wrap items-center gap-2 max-sm:w-full">
        {number > 1 && (
          <Button size="sm" variant="ghost" onClick={() => onMove(number - 1, runId)}>
            Back
          </Button>
        )}
        {!canContinue && !step.required && (
          <Button size="sm" variant="ghost" onClick={() => onMove(number + 1, runId)}>
            Skip
          </Button>
        )}
        {status !== "done" && (
          <Button size="sm" onClick={show}>
            Show me
          </Button>
        )}
        {canContinue && (
          <Button size="sm" variant="primary" onClick={() => onMove(number + 1, runId)}>
            {number === steps.length ? "Finish" : "Next step"}
            <ArrowRight aria-hidden className="size-4" />
          </Button>
        )}
        <IconButton label="Hide walkthrough" onClick={onHide} className="size-8 max-sm:ml-auto">
          <X aria-hidden className="size-4" />
        </IconButton>
      </div>
    </>
  );
}

/** True when the address already has the path and every parameter of `href`. */
function isShowing(href: string): boolean {
  const wanted = new URL(href, window.location.origin);
  const current = new URLSearchParams(window.location.search);
  return (
    wanted.pathname === window.location.pathname &&
    [...wanted.searchParams].every(([name, value]) => current.get(name) === value)
  );
}

/** Scrolls only as far as needed to show the element between the page header and the dock. */
function reveal(element: Element): void {
  element.scrollIntoView({ block: "nearest" });
  const covered = HEADER_PX - element.getBoundingClientRect().top;
  if (covered > 0) window.scrollBy(0, -covered);
}

const INPUT_EVENTS = ["wheel", "touchstart", "pointerdown", "keydown"] as const;

/**
 * Shows the step's control when its screen opens. Screens load in parts and push it further down,
 * so this follows the page for a moment, or until the visitor does something.
 */
function useReveal(target: string, href: string) {
  const pathname = usePathname();
  const active = pathname === href.split("?")[0];
  useEffect(() => {
    if (!active) return;
    const observer = new ResizeObserver(() => {
      const element = document.querySelector(target);
      if (element) reveal(element);
    });
    const stop = () => observer.disconnect();
    observer.observe(document.body);
    const timer = setTimeout(stop, FOLLOW_MS);
    for (const name of INPUT_EVENTS) window.addEventListener(name, stop, { passive: true });
    return () => {
      stop();
      clearTimeout(timer);
      for (const name of INPUT_EVENTS) window.removeEventListener(name, stop);
    };
  }, [active, target]);
}

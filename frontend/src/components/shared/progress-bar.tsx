import { cn } from "@/utils/cn";

interface ProgressBarProps {
  label: string;
  /** From 0 to 1. */
  value: number;
  failed?: boolean;
}

export function ProgressBar({ label, value, failed }: ProgressBarProps) {
  const percent = Math.round(value * 100);
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent}
      className="h-1.5 overflow-hidden rounded-full bg-gray-100"
    >
      <div
        className={cn(
          "h-full rounded-full transition-[width] duration-150",
          failed ? "bg-error" : "bg-brand-accent",
        )}
        style={{ width: `${percent}%` }}
      />
    </div>
  );
}

import type { LucideIcon } from "lucide-react";

/** A line icon inside the corner marks of the TruSample symbol. */
export function FramedIcon({ icon: Icon }: { icon: LucideIcon }) {
  return (
    <span aria-hidden className="relative inline-flex size-12 items-center justify-center">
      <svg
        viewBox="0 0 48 48"
        fill="none"
        strokeWidth="2"
        strokeLinecap="round"
        className="absolute inset-0 stroke-mint transition-[scale,stroke] duration-300 group-hover:scale-110 group-hover:stroke-brand-accent motion-reduce:transition-none"
      >
        <path d="M2 12V8a6 6 0 0 1 6-6h4M36 2h4a6 6 0 0 1 6 6v4M46 36v4a6 6 0 0 1-6 6h-4M12 46H8a6 6 0 0 1-6-6v-4" />
      </svg>
      <Icon className="size-6 text-brand-accent" strokeWidth={1.75} />
    </span>
  );
}

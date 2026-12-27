import type { LucideIcon } from "lucide-react";
import { useId } from "react";
import { cn } from "@/utils/cn";

export interface RadioCardOption<T extends string> {
  value: T;
  label: string;
  description: string;
  icon?: LucideIcon;
  disabled?: boolean;
}

interface RadioCardsProps<T extends string> {
  /** Names the group for screen readers. */
  legend: string;
  options: RadioCardOption<T>[];
  value: T;
  onChange: (value: T) => void;
  /** One option per line, for narrow places such as dialogs. */
  stacked?: boolean;
}

/** One choice out of three, each with a short explanation. */
export function RadioCards<T extends string>({
  legend,
  options,
  value,
  onChange,
  stacked = false,
}: RadioCardsProps<T>) {
  const name = useId();
  return (
    <fieldset className={cn("grid gap-3", !stacked && "sm:grid-cols-3")}>
      <legend className="sr-only">{legend}</legend>
      {options.map(({ value: option, label, description, icon: Icon, disabled }) => {
        const selected = option === value;
        return (
          <label
            key={option}
            className={cn(
              "flex items-center gap-3 rounded-xl border px-4 py-3 shadow-xs transition-colors",
              "has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-brand-accent",
              selected ? "border-brand-accent bg-brand-tint" : "border-line bg-white",
              disabled ? "cursor-not-allowed" : "cursor-pointer",
              !selected && !disabled && "hover:border-gray-300",
            )}
          >
            <input
              type="radio"
              name={name}
              value={option}
              checked={selected}
              disabled={disabled}
              onChange={() => onChange(option)}
              className="sr-only"
            />
            {Icon && (
              <Icon
                aria-hidden
                className={cn("size-5 shrink-0", selected ? "text-brand" : "text-muted")}
                strokeWidth={1.75}
              />
            )}
            <span className={cn(disabled && "opacity-50")}>
              <span className="block font-bold">{label}</span>
              <span className="block text-[13px] text-muted">{description}</span>
            </span>
          </label>
        );
      })}
    </fieldset>
  );
}

import { Card } from "@/components/shared/card";
import {
  ENGINE_CHECKS,
  type ValidationCheck,
  type ValidationEngine,
  type ValidationSetup,
} from "@/types";
import { checkLabels, engineLabels } from "@/utils/labels";

const engineDescriptions: Record<ValidationEngine, string> = {
  general: "Checks the quality of the dataset on its own.",
  methodology: "Compares the dataset with your verified methodology.",
};

const checkHints: Partial<Record<ValidationCheck, string>> = {
  statistical_anomalies: "Flagged for your review, not treated as errors",
  sample_size: "Counts unique experimental units, not rows",
};

/** Checks this setup can run. A requirement the methodology does not cover cannot be checked. */
export function availableChecks(setup: ValidationSetup, engine: ValidationEngine) {
  if (setup.blocked[engine]) return [];
  if (engine === "general") return ENGINE_CHECKS.general;
  return ENGINE_CHECKS.methodology.filter((check) =>
    setup.coveredRequirements.some((kind) => kind === check),
  );
}

interface EngineSettingsProps {
  engine: ValidationEngine;
  setup: ValidationSetup;
  /** False when the validation type leaves this engine out. */
  included: boolean;
  turnedOff: ReadonlySet<ValidationCheck>;
  onToggle: (check: ValidationCheck) => void;
}

export function EngineSettings({
  engine,
  setup,
  included,
  turnedOff,
  onToggle,
}: EngineSettingsProps) {
  const available = availableChecks(setup, engine);
  const enabled = included ? available.filter((check) => !turnedOff.has(check)) : [];
  let summary = `${enabled.length} of ${available.length} on`;
  if (setup.blocked[engine]) summary = "Unavailable";
  else if (!included) summary = "Not included";

  return (
    <Card>
      <fieldset disabled={!included}>
        <legend className="sr-only">{engineLabels[engine]} checks</legend>
        <div className="border-b border-line px-5 py-4">
          <div className="flex items-baseline justify-between gap-3">
            <h3 className="font-bold">{engineLabels[engine]}</h3>
            <p className="shrink-0 text-[13px] font-semibold text-muted tabular-nums">{summary}</p>
          </div>
          <p className="mt-0.5 text-muted">{engineDescriptions[engine]}</p>
        </div>
        <ul className="divide-y divide-line">
          {ENGINE_CHECKS[engine].map((check) => {
            const applicable = available.includes(check);
            const uncovered = !applicable && !setup.blocked[engine];
            const hint = uncovered ? "Not covered by this methodology" : checkHints[check];
            const active = included && applicable;
            return (
              <li key={check}>
                <label
                  className={`flex items-start gap-3 px-5 py-2.5 ${active ? "cursor-pointer hover:bg-brand-tint/60" : "text-muted"}`}
                >
                  <input
                    type="checkbox"
                    checked={active && !turnedOff.has(check)}
                    disabled={!active}
                    onChange={() => onToggle(check)}
                    className="mt-0.5 size-4 shrink-0 accent-brand"
                  />
                  <span>
                    <span className="block font-semibold">{checkLabels[check]}</span>
                    {hint && <span className="block text-[13px] text-muted">{hint}</span>}
                  </span>
                </label>
              </li>
            );
          })}
        </ul>
      </fieldset>
    </Card>
  );
}

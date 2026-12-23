export type LineageNodeState = "done" | "active" | "pending";

export interface LineageStep {
  id: string;
  label: string;
  state: LineageNodeState;
}

interface LineageStepperProps {
  steps: LineageStep[];
  ariaLabel?: string;
}

/**
 * Connected Rule Lineage horizontal node-and-path progression strip.
 */
export function LineageStepper({ steps, ariaLabel = "Rule lineage progress" }: LineageStepperProps) {
  return (
    <div className="lineage-stepper" role="list" aria-label={ariaLabel}>
      {steps.map((step, idx) => {
        const isLast = idx === steps.length - 1;
        return (
          <div key={step.id} className="lineage-step-wrap" role="listitem">
            <div className={`lineage-step ${step.state}`}>
              <span className="lineage-node" aria-hidden="true">
                {step.state === "done" && (
                  <svg width="10" height="10" viewBox="0 0 12 12" fill="none">
                    <path d="M2.5 6.3L5 8.8L9.5 3.6" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                )}
              </span>
              <span className="lineage-label">{step.label}</span>
            </div>
            {!isLast && (
              <span
                className={`lineage-track${step.state === "done" ? " done" : ""}`}
                aria-hidden="true"
              />
            )}
          </div>
        );
      })}
    </div>
  );
}

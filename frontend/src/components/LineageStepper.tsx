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
 * Swiss Editorial horizontal numbered progression index.
 */
export function LineageStepper({ steps, ariaLabel = "Rule lineage progress" }: LineageStepperProps) {
  return (
    <div className="lineage-stepper" role="list" aria-label={ariaLabel}>
      {steps.map((step, idx) => {
        const isLast = idx === steps.length - 1;
        const num = String(idx + 1).padStart(2, "0");
        return (
          <div key={step.id} className="lineage-step-wrap" role="listitem">
            <div className={`lineage-step ${step.state}`}>
              <span className="lineage-node" aria-hidden="true">
                {step.state === "done" ? (
                  <svg width="10" height="10" viewBox="0 0 12 12" fill="none">
                    <path d="M2.2 6.4L4.8 9L9.8 3.2" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                ) : (
                  num
                )}
              </span>
              <span className="lineage-label">{step.label.replace(/^\d+\.\s*/, "")}</span>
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

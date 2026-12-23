interface StatusBadgeProps {
  value: string;
}

const BADGE_CLASS: Record<string, string> = {
  APPROVED: "badge badge-success",
  PUBLISHED: "badge badge-success",
  VALID: "badge badge-success",
  VALIDATED: "badge badge-info",
  PARSED: "badge badge-success",
  CLEAN: "badge badge-success",
  COMPLETE: "badge badge-success",
  PASS: "badge badge-success",
  ACTIVE: "badge badge-success",
  SIMULATED: "badge badge-info",
  DRAFT: "badge badge-muted",
  INITIAL_EMPTY: "badge badge-muted",
  PROJECTED: "badge badge-warning",
  NEEDS_CLARIFICATION: "badge badge-warning",
  WARNING: "badge badge-warning",
  PTP_CONFLICT: "badge badge-warning",
  MUE_VIOLATION: "badge badge-warning",
  ROLLED_BACK: "badge badge-warning",
  BLOCKING: "badge badge-danger",
  REJECTED: "badge badge-danger",
  INVALID: "badge badge-danger",
  UNSUPPORTED: "badge badge-danger",
  ERROR: "badge badge-danger",
};

export function StatusBadge({ value }: StatusBadgeProps) {
  const cls = BADGE_CLASS[value.toUpperCase()] ?? "badge badge-muted";
  return <span className={cls}>{value}</span>;
}

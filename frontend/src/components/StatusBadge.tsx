interface StatusBadgeProps {
  value: string;
}

const BADGE_CLASS: Record<string, string> = {
  APPROVED: "badge badge-forest",
  PUBLISHED: "badge badge-forest",
  VALID: "badge badge-forest",
  VALIDATED: "badge badge-sage",
  PARSED: "badge badge-forest",
  CLEAN: "badge badge-forest",
  COMPLETE: "badge badge-forest",
  PASS: "badge badge-forest",
  ACTIVE: "badge badge-forest",
  SIMULATED: "badge badge-sage",
  DRAFT: "badge badge-stone",
  INITIAL_EMPTY: "badge badge-stone",
  PROJECTED: "badge badge-copper",
  NEEDS_CLARIFICATION: "badge badge-copper",
  NEEDS_MODIFIER_VALIDATION: "badge badge-copper",
  WARNING: "badge badge-copper",
  PTP_CONFLICT: "badge badge-copper",
  MUE_VIOLATION: "badge badge-copper",
  ROLLED_BACK: "badge badge-copper",
  BLOCKING: "badge badge-oxblood",
  REJECTED: "badge badge-oxblood",
  INVALID: "badge badge-oxblood",
  UNSUPPORTED: "badge badge-oxblood",
  ERROR: "badge badge-oxblood",
};

export function StatusBadge({ value }: StatusBadgeProps) {
  const cls = BADGE_CLASS[value.toUpperCase()] ?? "badge badge-stone";
  return <span className={cls}>{value}</span>;
}

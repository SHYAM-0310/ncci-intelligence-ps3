interface BrandMarkProps {
  size?: number;
  variant?: "rail" | "ink";
}

/**
 * The Lineage Fork — geometric logo symbol for NCCI INTELLIGENCE.
 * Three precision nodes linked by directed rule paths representing
 * PTP pair directionality, version branching, and immutable lineage.
 */
export function BrandMark({ size = 28, variant = "rail" }: BrandMarkProps) {
  const stroke = variant === "rail" ? "#E2E8F0" : "#0F172A";
  const accent = variant === "rail" ? "#3B82F6" : "#1D4ED8";
  const nodeFill = variant === "rail" ? "#111827" : "#FFFFFF";

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 28 28"
      fill="none"
      aria-hidden="true"
      style={{ flexShrink: 0, display: "block" }}
    >
      {/* Directed spine & lineage branch */}
      <path
        d="M6.5 20.5L13.5 14M13.5 14L21 7.5M13.5 14L21 20.5"
        stroke={stroke}
        strokeWidth="1.9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M6.5 7.5L13.5 14"
        stroke={accent}
        strokeWidth="1.9"
        strokeLinecap="round"
      />
      {/* Origin nodes */}
      <circle cx="6.5" cy="7.5" r="2.7" fill={accent} />
      <circle cx="6.5" cy="20.5" r="2.5" fill={nodeFill} stroke={stroke} strokeWidth="1.8" />
      {/* Junction decision node */}
      <circle cx="13.5" cy="14" r="2.7" fill={nodeFill} stroke={stroke} strokeWidth="1.9" />
      {/* Resolved output nodes */}
      <circle cx="21" cy="7.5" r="2.5" fill={nodeFill} stroke={stroke} strokeWidth="1.8" />
      <circle cx="21" cy="20.5" r="2.5" fill={accent} />
    </svg>
  );
}

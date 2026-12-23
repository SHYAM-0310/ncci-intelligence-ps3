interface BrandMarkProps {
  size?: number;
  variant?: "forest" | "ivory";
}

/**
 * NCCI INTELLIGENCE — Editorial Botanical Crest / Lineage Fork.
 * Three precision nodes linked by directed rule paths representing
 * PTP pair directionality, quarterly branching, and immutable lineage.
 */
export function BrandMark({ size = 28, variant = "forest" }: BrandMarkProps) {
  const frameBg = variant === "forest" ? "#163A2C" : "#FDFCFA";
  const frameStroke = variant === "forest" ? "#163A2C" : "#C7D5CC";
  const primary = variant === "forest" ? "#F6F4EE" : "#163A2C";
  const accent = variant === "forest" ? "#D29B74" : "#A45A2F";
  const nodeBg = variant === "forest" ? "#163A2C" : "#FDFCFA";

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      style={{ flexShrink: 0, display: "block" }}
    >
      <rect x="0.75" y="0.75" width="30.5" height="30.5" rx="3" fill={frameBg} stroke={frameStroke} strokeWidth="1.5" />
      {/* Directed rule spine & branch */}
      <path
        d="M8.5 22.5L15.5 16M15.5 16L23.5 9.5M15.5 16L23.5 22.5"
        stroke={primary}
        strokeWidth="1.65"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M8.5 9.5L15.5 16"
        stroke={accent}
        strokeWidth="1.65"
        strokeLinecap="round"
      />
      {/* Precision nodes */}
      <circle cx="8.5" cy="9.5" r="2.6" fill={accent} />
      <circle cx="8.5" cy="22.5" r="2.35" fill={nodeBg} stroke={primary} strokeWidth="1.6" />
      <circle cx="15.5" cy="16" r="2.6" fill={nodeBg} stroke={primary} strokeWidth="1.65" />
      <circle cx="23.5" cy="9.5" r="2.35" fill={nodeBg} stroke={primary} strokeWidth="1.6" />
      <circle cx="23.5" cy="22.5" r="2.4" fill={accent} />
    </svg>
  );
}

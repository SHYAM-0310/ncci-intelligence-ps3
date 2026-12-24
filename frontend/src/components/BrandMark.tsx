interface BrandMarkProps {
  size?: number;
  variant?: "forest" | "ivory";
}

/**
 * NCCI Intelligence — Clean enterprise mark representing directed
 * PTP code pairs and versioned rule governance.
 */
export function BrandMark({ size = 28, variant = "forest" }: BrandMarkProps) {
  const frameBg = variant === "forest" ? "#1E3454" : "#FFFFFF";
  const frameStroke = variant === "forest" ? "#2E4A73" : "#CBD5E1";
  const primary = variant === "forest" ? "#FFFFFF" : "#132238";
  const accent = variant === "forest" ? "#F97316" : "#E05A1E";
  const nodeBg = variant === "forest" ? "#1E3454" : "#FFFFFF";

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      style={{ flexShrink: 0, display: "block" }}
    >
      <rect x="0.75" y="0.75" width="30.5" height="30.5" rx="7" fill={frameBg} stroke={frameStroke} strokeWidth="1.25" />
      <path
        d="M9 22L15.5 16M15.5 16L23 10M15.5 16L23 22"
        stroke={primary}
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M9 10L15.5 16"
        stroke={accent}
        strokeWidth="1.8"
        strokeLinecap="round"
      />
      <circle cx="9" cy="10" r="2.4" fill={accent} />
      <circle cx="9" cy="22" r="2.2" fill={nodeBg} stroke={primary} strokeWidth="1.7" />
      <circle cx="15.5" cy="16" r="2.4" fill={primary} />
      <circle cx="23" cy="10" r="2.2" fill={nodeBg} stroke={primary} strokeWidth="1.7" />
      <circle cx="23" cy="22" r="2.3" fill={accent} />
    </svg>
  );
}

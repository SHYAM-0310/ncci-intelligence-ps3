interface ComparisonChartProps {
  baselineCount: number;
  proposedCount: number;
  baselineLabel: string;
  proposedLabel: string;
}

/**
 * Pure SVG Baseline vs. Proposed paired comparison chart for Impact Analysis.
 */
export function ComparisonChart({
  baselineCount,
  proposedCount,
  baselineLabel,
  proposedLabel,
}: ComparisonChartProps) {
  const maxVal = Math.max(2, baselineCount, proposedCount);
  const delta = proposedCount - baselineCount;
  const padLeft = 185;
  const padRight = 135;
  const plotW = 360;
  const viewW = padLeft + plotW + padRight;
  const viewH = 122;

  const xOf = (v: number) => padLeft + (v / maxVal) * plotW;
  const ticks = maxVal <= 4
    ? Array.from({ length: maxVal + 1 }, (_, i) => i)
    : [0, Math.round(maxVal / 2), maxVal];

  const rows = [
    { label: baselineLabel, value: baselineCount, color: "#64748B", isProposed: false },
    { label: proposedLabel, value: proposedCount, color: "#1D4ED8", isProposed: true },
  ];

  return (
    <svg
      viewBox={`0 0 ${viewW} ${viewH}`}
      className="svg-chart"
      role="img"
      aria-label={`Baseline ${baselineCount} conflicts vs Proposed ${proposedCount} conflicts`}
    >
      {/* Gridlines */}
      {ticks.map((t) => {
        const x = xOf(t);
        return (
          <g key={t}>
            <line x1={x} y1={14} x2={x} y2={88} stroke="#E5E7EB" strokeWidth="1" />
            <text
              x={x}
              y={108}
              textAnchor="middle"
              fill="#64748B"
              fontSize="11"
              fontWeight="500"
              fontFamily="inherit"
            >
              {t}
            </text>
          </g>
        );
      })}

      {/* Bars */}
      {rows.map((row, idx) => {
        const y = 20 + idx * 36;
        const barH = 24;
        const w = row.value === 0 ? 4 : Math.max(8, xOf(row.value) - padLeft);
        return (
          <g key={row.label}>
            <text
              x={padLeft - 14}
              y={y + barH / 2 + 4}
              textAnchor="end"
              fill="#334155"
              fontSize="12"
              fontWeight={row.isProposed ? "600" : "500"}
              fontFamily="inherit"
            >
              {row.label}
            </text>
            <rect
              x={padLeft}
              y={y}
              width={w}
              height={barH}
              rx="4"
              fill={row.value === 0 ? "#CBD5E1" : row.color}
            />
            <text
              x={padLeft + w + 10}
              y={y + barH / 2 + 4}
              fill="#0F172A"
              fontSize="12"
              fontWeight="600"
              fontFamily="inherit"
            >
              {row.value} {row.value === 1 ? "conflict" : "conflicts"}
            </text>
            {row.isProposed && delta !== 0 && (
              <g transform={`translate(${padLeft + w + 78}, ${y + 3})`}>
                <rect
                  x="0"
                  y="0"
                  width="54"
                  height="18"
                  rx="9"
                  fill={delta > 0 ? "#F0FDFA" : "#FEF2F2"}
                  stroke={delta > 0 ? "#99F6E4" : "#FECACA"}
                />
                <text
                  x="27"
                  y="12.5"
                  textAnchor="middle"
                  fill={delta > 0 ? "#0F766E" : "#B91C1C"}
                  fontSize="10.5"
                  fontWeight="600"
                  fontFamily="inherit"
                >
                  {delta > 0 ? `+${delta} new` : `${delta}`}
                </text>
              </g>
            )}
          </g>
        );
      })}
    </svg>
  );
}

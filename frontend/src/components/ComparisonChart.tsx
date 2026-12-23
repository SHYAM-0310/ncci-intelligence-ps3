interface ComparisonChartProps {
  baselineCount: number;
  proposedCount: number;
  baselineLabel: string;
  proposedLabel: string;
}

/**
 * Bespoke Swiss Editorial Baseline vs. Proposed comparison bar chart.
 */
export function ComparisonChart({
  baselineCount,
  proposedCount,
  baselineLabel,
  proposedLabel,
}: ComparisonChartProps) {
  const maxVal = Math.max(2, baselineCount, proposedCount);
  const delta = proposedCount - baselineCount;
  const padLeft = 198;
  const padRight = 152;
  const plotW = 350;
  const viewW = padLeft + plotW + padRight;
  const viewH = 126;

  const xOf = (v: number) => padLeft + (v / maxVal) * plotW;
  const ticks = maxVal <= 4
    ? Array.from({ length: maxVal + 1 }, (_, i) => i)
    : [0, Math.round(maxVal / 2), maxVal];

  const rows = [
    { label: baselineLabel, value: baselineCount, color: "#7B8A81", isProposed: false },
    { label: proposedLabel, value: proposedCount, color: "#163A2C", isProposed: true },
  ];

  return (
    <svg
      viewBox={`0 0 ${viewW} ${viewH}`}
      className="svg-chart"
      role="img"
      aria-label={`Baseline ${baselineCount} conflicts vs Proposed ${proposedCount} conflicts`}
    >
      <line x1={padLeft} y1={14} x2={padLeft + plotW} y2={14} stroke="#DDD9CE" strokeWidth="1" />
      <line x1={padLeft} y1={90} x2={padLeft + plotW} y2={90} stroke="#C5BFB1" strokeWidth="1" />

      {ticks.map((t) => {
        const x = xOf(t);
        return (
          <g key={t}>
            <line x1={x} y1={14} x2={x} y2={90} stroke="#DDD9CE" strokeWidth="1" />
            <text
              x={x}
              y={110}
              textAnchor="middle"
              fill="#69766F"
              fontSize="11"
              fontWeight="500"
              fontFamily="JetBrains Mono, Consolas, monospace"
            >
              {t}
            </text>
          </g>
        );
      })}

      {rows.map((row, idx) => {
        const y = 24 + idx * 36;
        const barH = 22;
        const w = row.value === 0 ? 3 : Math.max(8, xOf(row.value) - padLeft);
        return (
          <g key={row.label}>
            <text
              x={padLeft - 14}
              y={y + barH / 2 + 4}
              textAnchor="end"
              fill={row.isProposed ? "#16201B" : "#404E46"}
              fontSize="12"
              fontWeight={row.isProposed ? "600" : "500"}
              fontFamily="Inter, Segoe UI, sans-serif"
            >
              {row.label}
            </text>
            <rect
              x={padLeft}
              y={y}
              width={w}
              height={barH}
              rx="2"
              fill={row.value === 0 ? "#C5BFB1" : row.color}
            />
            <text
              x={padLeft + w + 10}
              y={y + barH / 2 + 4}
              fill="#16201B"
              fontSize="11.5"
              fontWeight="600"
              fontFamily="JetBrains Mono, Consolas, monospace"
            >
              {row.value} {row.value === 1 ? "conflict" : "conflicts"}
            </text>
            {row.isProposed && delta !== 0 && (
              <g transform={`translate(${padLeft + w + 88}, ${y + 2})`}>
                <rect
                  x="0"
                  y="0"
                  width="56"
                  height="18"
                  rx="2"
                  fill={delta > 0 ? "#F7ECE4" : "#E8F0EB"}
                  stroke={delta > 0 ? "#D9B296" : "#C7D5CC"}
                />
                <text
                  x="28"
                  y="12.5"
                  textAnchor="middle"
                  fill={delta > 0 ? "#A45A2F" : "#163A2C"}
                  fontSize="10"
                  fontWeight="600"
                  fontFamily="JetBrains Mono, Consolas, monospace"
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

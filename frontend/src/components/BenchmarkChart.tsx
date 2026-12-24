export interface BenchmarkSeriesItem {
  id: string;
  label: string;
  sublabel: string;
  seconds: number;
  kind: "measured-primary" | "measured-secondary" | "projected";
}

interface BenchmarkChartProps {
  items: BenchmarkSeriesItem[];
  targetSeconds?: number;
  maxSeconds?: number;
}

/**
 * Horizontal throughput chart comparing measured 1M-line sparse runs
 * against the 60s SLA target and the projected verbose estimate.
 */
export function BenchmarkChart({
  items,
  targetSeconds = 60,
  maxSeconds = 80,
}: BenchmarkChartProps) {
  const ticks = [0, 20, 40, 60, 80];
  const padLeft = 6;
  const padRight = 36;
  const plotW = 786;
  const viewW = padLeft + plotW + padRight;
  const rowH = 54;
  const padTop = 30;
  const plotH = items.length * rowH + 16;
  const viewH = padTop + plotH + 28;

  const xOf = (s: number) => padLeft + (Math.min(maxSeconds, Math.max(0, s)) / maxSeconds) * plotW;
  const targetX = xOf(targetSeconds);

  return (
    <div className="svg-chart-wrap" role="img" aria-label="1,000,000 claim-line throughput benchmark chart">
      <div className="chart-legend">
        <span className="legend-item">
          <span className="legend-swatch measured" /> Measured — Sparse Run 1 (1M lines)
        </span>
        <span className="legend-item">
          <span className="legend-swatch measured-alt" /> Measured — Sparse Run 2
        </span>
        <span className="legend-item">
          <span className="legend-swatch projected" /> Projected from 100K (not measured at 1M)
        </span>
      </div>

      <svg
        viewBox={`0 0 ${viewW} ${viewH}`}
        className="svg-chart"
        preserveAspectRatio="xMidYMid meet"
      >
        {/* Subtle SLA pass zone (< 60s) */}
        <rect
          x={padLeft}
          y={padTop}
          width={targetX - padLeft}
          height={plotH}
          fill="#F0FDF4"
          rx="2"
        />

        <line x1={padLeft} y1={padTop} x2={padLeft + plotW} y2={padTop} stroke="#E2E8F0" strokeWidth="1" />
        <line x1={padLeft} y1={padTop + plotH} x2={padLeft + plotW} y2={padTop + plotH} stroke="#CBD5E1" strokeWidth="1" />

        {ticks.map((t) => {
          const x = xOf(t);
          const isTarget = t === targetSeconds;
          return (
            <g key={t}>
              <line
                x1={x}
                y1={padTop}
                x2={x}
                y2={padTop + plotH}
                stroke={isTarget ? "#15803D" : "#E2E8F0"}
                strokeWidth={isTarget ? 1.5 : 1}
                strokeDasharray={isTarget ? "4 3" : undefined}
              />
              <text
                x={x}
                y={padTop + plotH + 19}
                textAnchor={t === 0 ? "start" : t === maxSeconds ? "end" : "middle"}
                fill={isTarget ? "#15803D" : "#64748B"}
                fontSize="11"
                fontWeight={isTarget ? "600" : "500"}
                fontFamily="JetBrains Mono, Consolas, monospace"
              >
                {isTarget ? `${t}s target` : `${t}s`}
              </text>
            </g>
          );
        })}

        <text
          x={padLeft + 10}
          y={padTop - 10}
          fill="#15803D"
          fontSize="10.5"
          fontWeight="600"
          letterSpacing="0.04em"
          fontFamily="Inter, Segoe UI, sans-serif"
        >
          PASS ZONE (&lt; {targetSeconds}s)
        </text>
        <text
          x={targetX - 8}
          y={padTop - 10}
          textAnchor="end"
          fill="#475569"
          fontSize="10.5"
          fontWeight="500"
          fontFamily="JetBrains Mono, Consolas, monospace"
        >
          {targetSeconds.toFixed(1)}s limit
        </text>

        {items.map((item, idx) => {
          const y = padTop + 14 + idx * rowH;
          const barH = 30;
          const w = Math.max(8, xOf(item.seconds) - padLeft);
          const isProj = item.kind === "projected";
          const fill =
            item.kind === "measured-primary"
              ? "#1B365D"
              : item.kind === "measured-secondary"
              ? "#4A6FA5"
              : "#FFFBEB";
          const textFill = isProj ? "#92400E" : "#FFFFFF";
          const parts = item.sublabel.split(" · ");

          return (
            <g key={item.id} className="chart-bar-group">
              <rect
                x={padLeft}
                y={y}
                width={w}
                height={barH}
                rx="4"
                fill={fill}
                stroke={isProj ? "#D97706" : "none"}
                strokeWidth={isProj ? 1.25 : 0}
                strokeDasharray={isProj ? "5 3" : undefined}
              />
              <text
                x={padLeft + 12}
                y={y + barH / 2 + 4}
                fill={textFill}
                fontSize="11.5"
                fontWeight="600"
                fontFamily="Inter, Segoe UI, sans-serif"
              >
                {item.label}
              </text>

              {parts.length === 2 ? (
                <g>
                  <text
                    x={padLeft + w + 10}
                    y={y + 12}
                    fill="#0F172A"
                    fontSize="10.5"
                    fontWeight="600"
                    fontFamily="JetBrains Mono, Consolas, monospace"
                  >
                    {parts[0]}
                  </text>
                  <text
                    x={padLeft + w + 10}
                    y={y + 26}
                    fill="#64748B"
                    fontSize="10"
                    fontWeight="500"
                    fontFamily="JetBrains Mono, Consolas, monospace"
                  >
                    {parts[1]}
                  </text>
                </g>
              ) : (
                <text
                  x={padLeft + w + 10}
                  y={y + barH / 2 + 4}
                  fill={isProj ? "#B45309" : "#0F172A"}
                  fontSize="10.5"
                  fontWeight="600"
                  fontFamily="JetBrains Mono, Consolas, monospace"
                >
                  {item.sublabel}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

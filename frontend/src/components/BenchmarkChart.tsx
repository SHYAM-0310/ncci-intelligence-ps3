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
 * Pure SVG editorial horizontal benchmark chart.
 * Clean axis ticks, pale emerald SLA pass zone (< 60s), solid measured bars,
 * and a delicate dashed outline for projected (non-measured at 1M) figures.
 */
export function BenchmarkChart({
  items,
  targetSeconds = 60,
  maxSeconds = 80,
}: BenchmarkChartProps) {
  const ticks = [0, 20, 40, 60, 80];
  const padLeft = 10;
  const padRight = 32;
  const plotW = 760;
  const viewW = padLeft + plotW + padRight;
  const rowH = 44;
  const padTop = 28;
  const plotH = items.length * rowH + 14;
  const viewH = padTop + plotH + 26;

  const xOf = (s: number) => padLeft + (Math.min(maxSeconds, Math.max(0, s)) / maxSeconds) * plotW;
  const targetX = xOf(targetSeconds);

  return (
    <div className="svg-chart-wrap" role="img" aria-label="1,000,000 claim-line throughput benchmark chart">
      <div className="chart-legend">
        <span className="legend-item">
          <span className="legend-swatch measured" /> Measured (1M lines)
        </span>
        <span className="legend-item">
          <span className="legend-swatch measured-alt" /> Measured Run 2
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
        {/* Soft emerald SLA target pass zone (< 60s) */}
        <rect
          x={padLeft}
          y={padTop}
          width={targetX - padLeft}
          height={plotH}
          fill="#ECFDF5"
          rx="4"
        />

        {/* Vertical axis gridlines */}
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
                stroke={isTarget ? "#0F766E" : "#E5E7EB"}
                strokeWidth={isTarget ? 1.4 : 1}
                strokeDasharray={isTarget ? "4 3" : undefined}
              />
              <text
                x={x}
                y={padTop + plotH + 18}
                textAnchor={t === 0 ? "start" : t === maxSeconds ? "end" : "middle"}
                fill={isTarget ? "#0F766E" : "#64748B"}
                fontSize="11"
                fontWeight={isTarget ? "600" : "500"}
                fontFamily="inherit"
              >
                {isTarget ? `${t}s Target` : `${t}s`}
              </text>
            </g>
          );
        })}

        {/* SLA Zone Header Label */}
        <text
          x={padLeft + 10}
          y={padTop - 10}
          fill="#0F766E"
          fontSize="11"
          fontWeight="600"
          fontFamily="inherit"
        >
          Target pass zone (&lt; {targetSeconds}s)
        </text>
        <text
          x={targetX - 6}
          y={padTop - 10}
          textAnchor="end"
          fill="#0F766E"
          fontSize="11"
          fontWeight="600"
          fontFamily="inherit"
        >
          {targetSeconds.toFixed(1)}s SLA
        </text>

        {/* Data rows */}
        {items.map((item, idx) => {
          const y = padTop + 12 + idx * rowH;
          const barH = 26;
          const w = Math.max(8, xOf(item.seconds) - padLeft);
          const isProj = item.kind === "projected";
          const fill =
            item.kind === "measured-primary"
              ? "#1D4ED8"
              : item.kind === "measured-secondary"
              ? "#475569"
              : "#FFFBEB";
          const textFill = isProj ? "#92400E" : "#FFFFFF";

          return (
            <g key={item.id}>
              <rect
                x={padLeft}
                y={y}
                width={w}
                height={barH}
                rx="4"
                fill={fill}
                stroke={isProj ? "#D97706" : "none"}
                strokeWidth={isProj ? 1.2 : 0}
                strokeDasharray={isProj ? "4 3" : undefined}
              />
              <text
                x={padLeft + 12}
                y={y + barH / 2 + 4}
                fill={textFill}
                fontSize="11.5"
                fontWeight="600"
                fontFamily="inherit"
              >
                {item.label}
              </text>
              <text
                x={padLeft + w + 8}
                y={y + barH / 2 + 4}
                fill={isProj ? "#B45309" : "#0F172A"}
                fontSize="11"
                fontWeight="600"
                fontFamily="inherit"
              >
                {item.sublabel}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

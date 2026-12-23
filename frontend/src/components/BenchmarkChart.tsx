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
 * Bespoke Swiss Editorial horizontal throughput chart.
 * Keeps every metric label strictly clear of the dashed 60s SLA vertical rule.
 */
export function BenchmarkChart({
  items,
  targetSeconds = 60,
  maxSeconds = 80,
}: BenchmarkChartProps) {
  const ticks = [0, 20, 40, 60, 80];
  const padLeft = 6;
  const padRight = 32;
  const plotW = 790;
  const viewW = padLeft + plotW + padRight;
  const rowH = 56;
  const padTop = 30;
  const plotH = items.length * rowH + 14;
  const viewH = padTop + plotH + 30;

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
        {/* Subtle pale botanical pass zone (< 60s) */}
        <rect
          x={padLeft}
          y={padTop}
          width={targetX - padLeft}
          height={plotH}
          fill="#EBF1EC"
        />

        {/* Hairline top & bottom plot rules */}
        <line x1={padLeft} y1={padTop} x2={padLeft + plotW} y2={padTop} stroke="#C5BFB1" strokeWidth="1" />
        <line x1={padLeft} y1={padTop + plotH} x2={padLeft + plotW} y2={padTop + plotH} stroke="#C5BFB1" strokeWidth="1" />

        {/* Vertical axis ticks */}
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
                stroke={isTarget ? "#163A2C" : "#DDD9CE"}
                strokeWidth={isTarget ? 1.5 : 1}
                strokeDasharray={isTarget ? "4 3" : undefined}
              />
              <text
                x={x}
                y={padTop + plotH + 20}
                textAnchor={t === 0 ? "start" : t === maxSeconds ? "end" : "middle"}
                fill={isTarget ? "#163A2C" : "#69766F"}
                fontSize="11"
                fontWeight={isTarget ? "600" : "500"}
                fontFamily="JetBrains Mono, Consolas, monospace"
              >
                {isTarget ? `${t}s SLA` : `${t}s`}
              </text>
            </g>
          );
        })}

        {/* Zone captions */}
        <text
          x={padLeft + 10}
          y={padTop - 10}
          fill="#163A2C"
          fontSize="10.5"
          fontWeight="600"
          letterSpacing="0.06em"
          fontFamily="Inter, Segoe UI, sans-serif"
        >
          TARGET PASS ZONE  (&lt; {targetSeconds}s)
        </text>
        <text
          x={targetX - 8}
          y={padTop - 10}
          textAnchor="end"
          fill="#404E46"
          fontSize="10.5"
          fontWeight="500"
          fontFamily="JetBrains Mono, Consolas, monospace"
        >
          {targetSeconds.toFixed(1)}s threshold
        </text>

        {/* Data bars — sublabels stacked into two clean lines inside their own zone */}
        {items.map((item, idx) => {
          const y = padTop + 14 + idx * rowH;
          const barH = 32;
          const w = Math.max(8, xOf(item.seconds) - padLeft);
          const isProj = item.kind === "projected";
          const fill =
            item.kind === "measured-primary"
              ? "#163A2C"
              : item.kind === "measured-secondary"
              ? "#5F7F6E"
              : "#F7ECE4";
          const textFill = isProj ? "#7D4220" : "#F6F4EE";
          const parts = item.sublabel.split(" · ");

          return (
            <g key={item.id} className="chart-bar-group">
              <rect
                x={padLeft}
                y={y}
                width={w}
                height={barH}
                rx="2"
                fill={fill}
                stroke={isProj ? "#A45A2F" : "none"}
                strokeWidth={isProj ? 1.3 : 0}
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
                    y={y + 13}
                    fill="#16201B"
                    fontSize="10.25"
                    fontWeight="600"
                    fontFamily="JetBrains Mono, Consolas, monospace"
                  >
                    {parts[0]}
                  </text>
                  <text
                    x={padLeft + w + 10}
                    y={y + 27}
                    fill="#404E46"
                    fontSize="9.75"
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
                  fill={isProj ? "#A45A2F" : "#16201B"}
                  fontSize="10.25"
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

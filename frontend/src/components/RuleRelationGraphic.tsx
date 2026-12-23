interface PtpDiagramProps {
  col1: string;
  col2: string;
  modifierIndicator: "0" | "1" | "9";
  category: string;
  quarter: string;
}

/**
 * Editorial SVG visualization for directed PTP code-pair relationships.
 */
export function PtpRelationDiagram({
  col1,
  col2,
  modifierIndicator,
  category,
  quarter,
}: PtpDiagramProps) {
  const c1 = col1.trim().toUpperCase() || "COL 1";
  const c2 = col2.trim().toUpperCase() || "COL 2";
  const strokeColor =
    modifierIndicator === "0"
      ? "#8B2635"
      : modifierIndicator === "1"
      ? "#A45A2F"
      : "#69766F";
  const badgeBg =
    modifierIndicator === "0"
      ? "#F8ECED"
      : modifierIndicator === "1"
      ? "#F7ECE4"
      : "#EFECE3";
  const indTitle =
    modifierIndicator === "0"
      ? "0 · Hard Stop"
      : modifierIndicator === "1"
      ? "1 · Modifier Check"
      : "9 · Not Applicable";

  return (
    <div className="relation-plate" aria-label={`Directed PTP pair ${c1} to ${c2}`}>
      <svg viewBox="0 0 460 100" className="svg-chart" preserveAspectRatio="xMidYMid meet">
        {/* Top micro-legend */}
        <text x="18" y="15" fill="#69766F" fontSize="8.5" fontWeight="600" letterSpacing="0.08em" fontFamily="JetBrains Mono, monospace">
          DIRECTED PAIR  (COL 1 → COL 2)
        </text>
        <text x="442" y="15" textAnchor="end" fill="#404E46" fontSize="8.5" fontWeight="600" letterSpacing="0.06em" fontFamily="JetBrains Mono, monospace">
          ORDER-SENSITIVE
        </text>

        {/* Horizontal architectural baseline */}
        <line x1="18" y1="56" x2="442" y2="56" stroke="#DDD9CE" strokeWidth="1" strokeDasharray="3 3" />

        {/* Column 1 node */}
        <rect x="18" y="30" width="114" height="52" rx="2" fill="#FDFCFA" stroke="#163A2C" strokeWidth="1.5" />
        <text x="75" y="49" textAnchor="middle" fill="#69766F" fontSize="8.5" fontWeight="600" letterSpacing="0.09em" fontFamily="Inter, sans-serif">
          COLUMN 1
        </text>
        <text x="75" y="69" textAnchor="middle" fill="#16201B" fontSize="14.5" fontWeight="600" fontFamily="JetBrains Mono, monospace">
          {c1}
        </text>

        {/* Directed arrow */}
        <line x1="132" y1="56" x2="318" y2="56" stroke={strokeColor} strokeWidth="1.8" />
        <polygon points="327,56 316,50.5 316,61.5" fill={strokeColor} />

        {/* Center indicator badge */}
        <rect x="164" y="37" width="128" height="38" rx="2" fill={badgeBg} stroke={strokeColor} strokeWidth="1.25" />
        <text x="228" y="52" textAnchor="middle" fill="#404E46" fontSize="8" fontWeight="600" letterSpacing="0.07em" fontFamily="Inter, sans-serif">
          MOD INDICATOR
        </text>
        <text x="228" y="67" textAnchor="middle" fill={strokeColor} fontSize="10.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">
          {indTitle}
        </text>

        {/* Column 2 node */}
        <rect x="328" y="30" width="114" height="52" rx="2" fill="#E8F0EB" stroke="#163A2C" strokeWidth="1.5" />
        <text x="385" y="49" textAnchor="middle" fill="#404E46" fontSize="8.5" fontWeight="600" letterSpacing="0.09em" fontFamily="Inter, sans-serif">
          COLUMN 2
        </text>
        <text x="385" y="69" textAnchor="middle" fill="#163A2C" fontSize="14.5" fontWeight="600" fontFamily="JetBrains Mono, monospace">
          {c2}
        </text>
      </svg>
      <div className="relation-plate-meta">
        <span className="relation-legend-inline">
          <span className="relation-dot" style={{ background: strokeColor }} />
          {modifierIndicator === "0" ? "No modifier bypass permitted" : modifierIndicator === "1" ? "NCCI modifier requires validation" : "Edit inactive / not applicable"}
        </span>
        <span className="mono">{category} · {quarter || "—"}</span>
      </div>
    </div>
  );
}

interface MueThresholdProps {
  procedureCode: string;
  mueValue: number;
  maiCode: 1 | 2 | 3;
  category: string;
  quarter: string;
  observedUnits?: number;
}

/**
 * Editorial SVG visualization for MUE unit threshold & MAI scope.
 */
export function MueThresholdDiagram({
  procedureCode,
  mueValue,
  maiCode,
  category,
  quarter,
  observedUnits,
}: MueThresholdProps) {
  const code = procedureCode.trim().toUpperCase() || "HCPCS";
  const safeVal = Number.isFinite(mueValue) && mueValue >= 0 ? mueValue : 0;
  const maxScale = Math.max(4, safeVal + 2, observedUnits ? observedUnits + 1 : 0);
  const trackX = 24;
  const trackW = 412;
  const threshX = trackX + (safeVal / maxScale) * trackW;
  const obsX = observedUnits !== undefined ? trackX + (Math.min(maxScale, observedUnits) / maxScale) * trackW : null;
  const isOver = observedUnits !== undefined && observedUnits > safeVal;

  return (
    <div className="relation-plate" aria-label={`MUE threshold for ${code}: maximum ${safeVal} units`}>
      <svg viewBox="0 0 460 100" className="svg-chart" preserveAspectRatio="xMidYMid meet">
        <text x={trackX} y="20" fill="#16201B" fontSize="13.5" fontWeight="600" fontFamily="JetBrains Mono, monospace">
          {code}
        </text>
        <text x={trackX + trackW} y="20" textAnchor="end" fill="#163A2C" fontSize="10.5" fontWeight="600" fontFamily="JetBrains Mono, monospace">
          MAI {maiCode} · Max {safeVal} {safeVal === 1 ? "unit" : "units"}
        </text>

        {/* Scale labels inside bar ends */}
        <text x={trackX} y="37" fill="#404E46" fontSize="8" fontWeight="600" letterSpacing="0.06em" fontFamily="Inter, sans-serif">
          ALLOWABLE
        </text>
        <text x={trackX + trackW} y="37" textAnchor="end" fill="#A45A2F" fontSize="8" fontWeight="600" letterSpacing="0.06em" fontFamily="Inter, sans-serif">
          EXCEEDS LIMIT
        </text>

        {/* Allowable zone */}
        <rect x={trackX} y="44" width={Math.max(0, threshX - trackX)} height="20" rx="1" fill="#E8F0EB" stroke="#C2D2C8" strokeWidth="1" />
        {/* Exceedance zone */}
        <rect x={threshX} y="44" width={Math.max(0, trackX + trackW - threshX)} height="20" rx="1" fill="#F7ECE4" stroke="#E0C3AD" strokeWidth="1" />

        {/* Threshold marker */}
        <line x1={threshX} y1="36" x2={threshX} y2="72" stroke="#163A2C" strokeWidth="2.2" />
        <text x={threshX} y="87" textAnchor="middle" fill="#163A2C" fontSize="10" fontWeight="700" fontFamily="JetBrains Mono, monospace">
          Cap: {safeVal}
        </text>

        {/* Optional observed units marker */}
        {obsX !== null && observedUnits !== undefined && (
          <g>
            <circle cx={obsX} cy="54" r="5" fill={isOver ? "#8B2635" : "#163A2C"} />
            <text x={obsX} y="35" textAnchor="middle" fill={isOver ? "#8B2635" : "#163A2C"} fontSize="9.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">
              {observedUnits}
            </text>
          </g>
        )}

        <text x={trackX} y="87" fill="#69766F" fontSize="9.5" fontFamily="JetBrains Mono, monospace">0</text>
        <text x={trackX + trackW} y="87" textAnchor="end" fill="#69766F" fontSize="9.5" fontFamily="JetBrains Mono, monospace">{maxScale}+</text>
      </svg>
      <div className="relation-plate-meta">
        <span>{maiCode === 1 ? "Line-level unit limit" : maiCode === 2 ? "DOS policy aggregate limit" : "DOS clinical aggregate limit"}</span>
        <span className="mono">{category} · {quarter || "—"}</span>
      </div>
    </div>
  );
}

interface PtpDiagramProps {
  col1: string;
  col2: string;
  modifierIndicator: "0" | "1" | "9";
  category: string;
  quarter: string;
}

/**
 * Visual diagram for directed (Column 1 -> Column 2) PTP code-pair relationships.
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
      ? "#B91C1C"
      : modifierIndicator === "1"
      ? "#B45309"
      : "#64748B";
  const badgeBg =
    modifierIndicator === "0"
      ? "#FEF2F2"
      : modifierIndicator === "1"
      ? "#FFFBEB"
      : "#F1F5F9";
  const indTitle =
    modifierIndicator === "0"
      ? "0 · Hard Stop"
      : modifierIndicator === "1"
      ? "1 · Modifier Check"
      : "9 · Not Applicable";

  return (
    <div className="relation-plate" aria-label={`Directed PTP pair ${c1} to ${c2}`}>
      <svg viewBox="0 0 460 100" className="svg-chart" preserveAspectRatio="xMidYMid meet">
        <text x="18" y="15" fill="#64748B" fontSize="9" fontWeight="600" letterSpacing="0.05em" fontFamily="Inter, sans-serif">
          DIRECTED PAIR (COL 1 → COL 2)
        </text>
        <text x="442" y="15" textAnchor="end" fill="#475569" fontSize="9" fontWeight="600" letterSpacing="0.04em" fontFamily="Inter, sans-serif">
          ORDER-SENSITIVE
        </text>

        <line x1="18" y1="56" x2="442" y2="56" stroke="#CBD5E1" strokeWidth="1" strokeDasharray="3 3" />

        <rect x="18" y="30" width="114" height="52" rx="6" fill="#FFFFFF" stroke="#1B365D" strokeWidth="1.5" />
        <text x="75" y="49" textAnchor="middle" fill="#64748B" fontSize="8.5" fontWeight="600" letterSpacing="0.06em" fontFamily="Inter, sans-serif">
          COLUMN 1
        </text>
        <text x="75" y="69" textAnchor="middle" fill="#0F172A" fontSize="14.5" fontWeight="600" fontFamily="JetBrains Mono, monospace">
          {c1}
        </text>

        <line x1="132" y1="56" x2="318" y2="56" stroke={strokeColor} strokeWidth="1.8" />
        <polygon points="327,56 316,50.5 316,61.5" fill={strokeColor} />

        <rect x="164" y="37" width="128" height="38" rx="6" fill={badgeBg} stroke={strokeColor} strokeWidth="1.25" />
        <text x="228" y="52" textAnchor="middle" fill="#475569" fontSize="8" fontWeight="600" letterSpacing="0.05em" fontFamily="Inter, sans-serif">
          MOD INDICATOR
        </text>
        <text x="228" y="67" textAnchor="middle" fill={strokeColor} fontSize="10.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">
          {indTitle}
        </text>

        <rect x="328" y="30" width="114" height="52" rx="6" fill="#F1F5FA" stroke="#1B365D" strokeWidth="1.5" />
        <text x="385" y="49" textAnchor="middle" fill="#475569" fontSize="8.5" fontWeight="600" letterSpacing="0.06em" fontFamily="Inter, sans-serif">
          COLUMN 2
        </text>
        <text x="385" y="69" textAnchor="middle" fill="#1B365D" fontSize="14.5" fontWeight="600" fontFamily="JetBrains Mono, monospace">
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
 * Visual threshold bar for MUE maximum unit limits & MAI scope.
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
        <text x={trackX} y="20" fill="#0F172A" fontSize="13.5" fontWeight="600" fontFamily="JetBrains Mono, monospace">
          {code}
        </text>
        <text x={trackX + trackW} y="20" textAnchor="end" fill="#1B365D" fontSize="10.5" fontWeight="600" fontFamily="JetBrains Mono, monospace">
          MAI {maiCode} · Max {safeVal} {safeVal === 1 ? "unit" : "units"}
        </text>

        <text x={trackX} y="37" fill="#15803D" fontSize="8" fontWeight="600" letterSpacing="0.05em" fontFamily="Inter, sans-serif">
          ALLOWABLE
        </text>
        <text x={trackX + trackW} y="37" textAnchor="end" fill="#B45309" fontSize="8" fontWeight="600" letterSpacing="0.05em" fontFamily="Inter, sans-serif">
          EXCEEDS LIMIT
        </text>

        <rect x={trackX} y="44" width={Math.max(0, threshX - trackX)} height="20" rx="3" fill="#DCFCE7" stroke="#86EFAC" strokeWidth="1" />
        <rect x={threshX} y="44" width={Math.max(0, trackX + trackW - threshX)} height="20" rx="3" fill="#FEF3C7" stroke="#FCD34D" strokeWidth="1" />

        <line x1={threshX} y1="36" x2={threshX} y2="72" stroke="#1B365D" strokeWidth="2.2" />
        <text x={threshX} y="87" textAnchor="middle" fill="#1B365D" fontSize="10" fontWeight="700" fontFamily="JetBrains Mono, monospace">
          Cap: {safeVal}
        </text>

        {obsX !== null && observedUnits !== undefined && (
          <g>
            <circle cx={obsX} cy="54" r="5" fill={isOver ? "#B91C1C" : "#15803D"} />
            <text x={obsX} y="35" textAnchor="middle" fill={isOver ? "#B91C1C" : "#15803D"} fontSize="9.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">
              {observedUnits}
            </text>
          </g>
        )}

        <text x={trackX} y="87" fill="#64748B" fontSize="9.5" fontFamily="JetBrains Mono, monospace">0</text>
        <text x={trackX + trackW} y="87" textAnchor="end" fill="#64748B" fontSize="9.5" fontFamily="JetBrains Mono, monospace">{maxScale}+</text>
      </svg>
      <div className="relation-plate-meta">
        <span>{maiCode === 1 ? "Line-level unit limit" : maiCode === 2 ? "DOS policy aggregate limit" : "DOS clinical aggregate limit"}</span>
        <span className="mono">{category} · {quarter || "—"}</span>
      </div>
    </div>
  );
}

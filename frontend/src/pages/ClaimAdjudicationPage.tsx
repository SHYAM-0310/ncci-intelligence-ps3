import { useState } from "react";
import { CopyableMono } from "../components/CopyableMono";
import type { ApiMode, NavPage } from "../components/Layout";
import { StatusBadge } from "../components/StatusBadge";
import { apiClient, ApiError } from "../services/apiClient";
import type {
  ClaimProcessRequestPayload,
  ClaimProcessResponse,
  OverlaySnapshot,
  RuleCategory,
} from "../types/api";

interface ClaimAdjudicationPageProps {
  apiMode?: ApiMode;
  activeOverlay: OverlaySnapshot | null;
  onNotify: (kind: "success" | "error" | "info", message: string) => void;
  onNavigate: (page: NavPage) => void;
}

interface EditableLine {
  claim_line_id: string;
  procedure_code: string;
  units: string;
  modifier_1: string;
}

type EvalMode = "cms_only" | "cms_plus_custom";

const SYNTHETIC_DEMO_CLAIM = {
  claim_id: "DEMO-LIVE-001",
  date_of_service: "2027-01-15",
  category: "practitioner" as RuleCategory,
  beneficiary_id: "BENE-DEMO-01",
  provider_id: "NPI-DEMO-01",
  lines: [
    { claim_line_id: "L1", procedure_code: "Z1001", units: "1", modifier_1: "" },
    { claim_line_id: "L2", procedure_code: "Z1002", units: "1", modifier_1: "" },
    { claim_line_id: "L3", procedure_code: "Z9001", units: "4", modifier_1: "" },
  ],
};

function getCmsExplanations(resp: ClaimProcessResponse): Array<Record<string, unknown>> {
  const report = resp.explanation_report;
  if (!report) return [];
  const items = report["explanations"];
  return Array.isArray(items) ? (items as Array<Record<string, unknown>>) : [];
}

export function ClaimAdjudicationPage({
  apiMode,
  activeOverlay,
  onNotify,
  onNavigate,
}: ClaimAdjudicationPageProps) {
  const [claimId, setClaimId] = useState("DEMO-CLAIM-001");
  const [dos, setDos] = useState("2027-01-15");
  const [category, setCategory] = useState<RuleCategory>("practitioner");
  const [beneficiaryId, setBeneficiaryId] = useState("BENE-DEMO-01");
  const [providerId, setProviderId] = useState("NPI-DEMO-01");
  const [lines, setLines] = useState<EditableLine[]>([
    { claim_line_id: "L1", procedure_code: "Z1001", units: "1", modifier_1: "" },
    { claim_line_id: "L2", procedure_code: "Z1002", units: "1", modifier_1: "" },
  ]);

  // Default strictly to CMS Only — never silently enable custom rules.
  const [mode, setMode] = useState<EvalMode>("cms_only");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ClaimProcessResponse | null>(null);
  const [compareCms, setCompareCms] = useState<ClaimProcessResponse | null>(null);
  const [compareCustom, setCompareCustom] = useState<ClaimProcessResponse | null>(null);

  const loadDemoSample = () => {
    setClaimId(SYNTHETIC_DEMO_CLAIM.claim_id);
    setDos(SYNTHETIC_DEMO_CLAIM.date_of_service);
    setCategory(SYNTHETIC_DEMO_CLAIM.category);
    setBeneficiaryId(SYNTHETIC_DEMO_CLAIM.beneficiary_id);
    setProviderId(SYNTHETIC_DEMO_CLAIM.provider_id);
    setLines(SYNTHETIC_DEMO_CLAIM.lines.map((l) => ({ ...l })));
    setError(null);
    onNotify("info", "Loaded synthetic demonstration claim (not real patient data).");
  };

  const updateLine = (idx: number, field: keyof EditableLine, val: string) => {
    setLines((prev) => prev.map((row, i) => (i === idx ? { ...row, [field]: val } : row)));
  };

  const addLine = () => {
    setLines((prev) => [
      ...prev,
      { claim_line_id: `L${prev.length + 1}`, procedure_code: "", units: "1", modifier_1: "" },
    ]);
  };

  const removeLine = (idx: number) => {
    setLines((prev) => (prev.length <= 1 ? prev : prev.filter((_, i) => i !== idx)));
  };

  const buildPayload = (applyOverlay: boolean): ClaimProcessRequestPayload | string => {
    if (!claimId.trim()) return "Claim ID is required.";
    if (!/^\d{4}-\d{2}-\d{2}$/.test(dos.trim())) return "Date of Service must use YYYY-MM-DD format.";
    if (lines.length === 0) return "At least one claim line is required.";

    const parsedLines = [];
    for (let i = 0; i < lines.length; i++) {
      const l = lines[i];
      if (!l.claim_line_id.trim()) return `Row ${i + 1}: Claim Line ID is required.`;
      const unitsTrim = l.units.trim();
      let unitsVal: number | null = null;
      if (unitsTrim !== "") {
        const n = Number(unitsTrim);
        if (!Number.isInteger(n) || n < 0) return `Row ${i + 1}: Units must be a non-negative integer or blank.`;
        unitsVal = n;
      }
      const modTrim = l.modifier_1.trim().toUpperCase();
      if (modTrim && (modTrim.length !== 2 || !/^[A-Z0-9]{2}$/.test(modTrim))) {
        return `Row ${i + 1}: Modifier must be 2 alphanumeric characters.`;
      }
      parsedLines.push({
        claim_line_id: l.claim_line_id.trim(),
        procedure_code: l.procedure_code.trim().toUpperCase() || null,
        units: unitsVal,
        modifier_1: modTrim || null,
      });
    }

    return {
      claim_id: claimId.trim(),
      date_of_service: dos.trim(),
      category,
      beneficiary_id: beneficiaryId.trim() || null,
      provider_id: providerId.trim() || null,
      lines: parsedLines,
      apply_custom_overlay: applyOverlay,
    };
  };

  const formatApiError = (err: unknown): string => {
    if (err instanceof ApiError) {
      if (err.status === 400) return `Validation error (HTTP 400): ${err.detail}`;
      if (err.status === 422) return `Schema validation error (HTTP 422): ${err.detail}`;
      if (err.status === 503) {
        return apiMode === "demo_no_cms"
          ? "Claim adjudication requires the official CMS PTP/MUE Parquet tables, which are excluded from this cloud demo. Run locally with licensed datasets to adjudicate claims."
          : `Service unavailable (HTTP 503): ${err.detail}`;
      }
      if (err.status === 0) return `Backend unreachable: ${err.detail}`;
      return `HTTP ${err.status}: ${err.detail}`;
    }
    return "Unexpected error while evaluating the claim.";
  };

  const handleEvaluate = async () => {
    if (busy) return;
    setError(null);
    setCompareCms(null);
    setCompareCustom(null);
    setResult(null);

    const applyOverlay = mode === "cms_plus_custom";
    const built = buildPayload(applyOverlay);
    if (typeof built === "string") {
      setError(built);
      return;
    }

    setBusy(true);
    try {
      const resp = await apiClient.processClaim(built);
      setResult(resp);
      onNotify("success", `Evaluated ${resp.claim_id ?? claimId} (${applyOverlay ? "CMS + Custom" : "CMS Only"})`);
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const handleCompareBoth = async () => {
    if (busy) return;
    setError(null);
    setResult(null);
    setCompareCms(null);
    setCompareCustom(null);

    const pCms = buildPayload(false);
    if (typeof pCms === "string") {
      setError(pCms);
      return;
    }
    const pCustom = buildPayload(true);
    if (typeof pCustom === "string") {
      setError(pCustom);
      return;
    }

    setBusy(true);
    try {
      // Two explicit live API requests using identical claim input.
      const resCms = await apiClient.processClaim(pCms);
      const resCustom = await apiClient.processClaim(pCustom);
      setCompareCms(resCms);
      setCompareCustom(resCustom);
      setResult(resCustom);
      onNotify("info", "Completed side-by-side comparison (2 live API requests).");
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const activeCmsExplanations = result ? getCmsExplanations(result) : [];

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-eyebrow">Operations</div>
          <h2>Live Adjudication</h2>
          <p>
            Evaluate a single claim interactively against official CMS NCCI rules. Multi-claim batch streams are also supported by the rules engine.
          </p>
        </div>
        <div className="btn-row" style={{ marginTop: 0 }}>
          <button type="button" className="btn" onClick={loadDemoSample} disabled={busy}>
            Load Demo Sample (Synthetic)
          </button>
          <button type="button" className="btn btn-ghost" onClick={() => onNavigate("published")}>
            Release Management →
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="studio-asymmetric">
        {/* LEFT: Claim Input & Mode Selection */}
        <section className="sheet">
          <div className="sheet-header">
            <div>
              <h3>Claim Input</h3>
              <div className="muted">Demonstration inputs only — never real PHI</div>
            </div>
            <span className="badge badge-stone mono">
              Overlay: {activeOverlay ? `v${activeOverlay.version} (${activeOverlay.rule_count} rules)` : "—"}
            </span>
          </div>

          <div className="form-grid" style={{ marginBottom: 12 }}>
            <div className="field">
              <label htmlFor="adj-claim-id">Claim ID</label>
              <input id="adj-claim-id" className="mono" value={claimId} onChange={(e) => setClaimId(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="adj-dos">Date of Service</label>
              <input id="adj-dos" className="mono" value={dos} onChange={(e) => setDos(e.target.value)} placeholder="YYYY-MM-DD" />
            </div>
            <div className="field">
              <label htmlFor="adj-cat">Category</label>
              <select id="adj-cat" value={category} onChange={(e) => setCategory(e.target.value as RuleCategory)}>
                <option value="practitioner">practitioner</option>
                <option value="hospital">hospital</option>
                <option value="dme">dme</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="adj-bene">Beneficiary ID</label>
              <input id="adj-bene" className="mono" value={beneficiaryId} onChange={(e) => setBeneficiaryId(e.target.value)} />
            </div>
            <div className="field" style={{ gridColumn: "1 / -1" }}>
              <label htmlFor="adj-prov">Provider ID</label>
              <input id="adj-prov" className="mono" value={providerId} onChange={(e) => setProviderId(e.target.value)} />
            </div>
          </div>

          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
            <span className="section-overline" style={{ margin: 0 }}>Claim Lines ({lines.length})</span>
            <button type="button" className="btn btn-ghost" onClick={addLine} disabled={busy}>
              + Add Line
            </button>
          </div>
          <div className="table-wrap" style={{ marginBottom: 16 }}>
            <table>
              <thead>
                <tr>
                  <th>Line ID</th>
                  <th>HCPCS/CPT</th>
                  <th>Units</th>
                  <th>Mod 1</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {lines.map((ln, idx) => (
                  <tr key={idx}>
                    <td style={{ width: "20%" }}>
                      <input
                        aria-label={`Line ${idx + 1} ID`}
                        className="mono"
                        style={{ width: "100%", minWidth: 46, padding: "5px 6px" }}
                        value={ln.claim_line_id}
                        onChange={(e) => updateLine(idx, "claim_line_id", e.target.value)}
                      />
                    </td>
                    <td style={{ width: "32%" }}>
                      <input
                        aria-label={`Line ${idx + 1} procedure code`}
                        className="mono"
                        style={{ width: "100%", minWidth: 68, padding: "5px 6px" }}
                        value={ln.procedure_code}
                        onChange={(e) => updateLine(idx, "procedure_code", e.target.value)}
                        placeholder="Z1001"
                      />
                    </td>
                    <td style={{ width: "20%" }}>
                      <input
                        aria-label={`Line ${idx + 1} units`}
                        className="mono"
                        style={{ width: "100%", minWidth: 44, padding: "5px 6px" }}
                        value={ln.units}
                        onChange={(e) => updateLine(idx, "units", e.target.value)}
                        placeholder="1"
                      />
                    </td>
                    <td style={{ width: "18%" }}>
                      <input
                        aria-label={`Line ${idx + 1} modifier`}
                        className="mono"
                        style={{ width: "100%", minWidth: 42, padding: "5px 6px" }}
                        value={ln.modifier_1}
                        onChange={(e) => updateLine(idx, "modifier_1", e.target.value)}
                        placeholder="—"
                      />
                    </td>
                    <td style={{ width: "10%", textAlign: "right" }}>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        style={{ padding: "4px 7px" }}
                        onClick={() => removeLine(idx)}
                        disabled={lines.length <= 1}
                        aria-label={`Remove line ${idx + 1}`}
                      >
                        ×
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="section-overline">Evaluation Mode</div>
          <div className="mode-options">
            <label className={`mode-option${mode === "cms_only" ? " selected" : ""}`}>
              <input
                type="radio"
                name="eval-mode"
                checked={mode === "cms_only"}
                onChange={() => setMode("cms_only")}
              />
              <span>
                <strong>Mode A — CMS Only</strong><br />
                <span className="muted" style={{ fontSize: 11 }}>Default · Official CMS rules only</span>
              </span>
            </label>
            <label className={`mode-option${mode === "cms_plus_custom" ? " selected" : ""}`}>
              <input
                type="radio"
                name="eval-mode"
                checked={mode === "cms_plus_custom"}
                onChange={() => setMode("cms_plus_custom")}
              />
              <span>
                <strong>Mode B — CMS + Published Custom Rules</strong><br />
                <span className="muted" style={{ fontSize: 11 }}>Opt-in · Adds published custom rules separately</span>
              </span>
            </label>
          </div>

          <div className="btn-row" style={{ marginTop: 0 }}>
            <button type="button" className="btn btn-primary" onClick={() => void handleEvaluate()} disabled={busy}>
              {busy ? "Evaluating…" : "Run Evaluation"}
            </button>
            <button type="button" className="btn" onClick={() => void handleCompareBoth()} disabled={busy}>
              Compare Both Modes
            </button>
          </div>
        </section>

        {/* RIGHT: Separated Results & Side-by-Side Comparison */}
        <div>
          {!result && !busy && (
            <section className="sheet">
              <div className="sheet-header">
                <h3>Adjudication Output</h3>
                <span className="badge badge-stone">Awaiting Request</span>
              </div>
              <div className="empty-state" style={{ padding: "48px 24px" }}>
                <strong>Ready for live claim adjudication</strong>
                Submit a claim in CMS Only mode, opt in to include published custom rules, or click Compare Both Modes to run both evaluations side by side.
              </div>
            </section>
          )}

          {result && (
            <>
              <div className="metric-strip-4 metric-strip-adjudicate">
                <div className="metric-cell">
                  <div className="metric-label">Status</div>
                  <div style={{ marginTop: 8 }}><StatusBadge value={result.processing_status} /></div>
                  <div className="metric-sub mono">{result.selected_quarter ?? "—"} · <span style={{ whiteSpace: "nowrap" }}>{result.elapsed_ms.toFixed(1)} ms</span></div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">CMS Conflicts</div>
                  <div className="metric-value">{result.summary_counts["total_conflicts"] ?? 0}</div>
                  <div className="metric-sub">Unresolved: {result.summary_counts["total_unresolved"] ?? 0}</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">Custom Findings</div>
                  <div className={`metric-value${result.custom_findings.length > 0 ? " forest" : ""}`}>
                    {result.custom_overlay_applied ? result.custom_findings.length : "Off"}
                  </div>
                  <div className="metric-sub">
                    {result.custom_overlay_applied
                      ? `Unresolved: ${result.custom_finding_counts["custom_unresolved"] ?? 0}`
                      : "CMS Only mode"}
                  </div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">CMS Snapshot</div>
                  <div style={{ marginTop: 8 }}>
                    <CopyableMono value={result.snapshot_id} label="Copy CMS snapshot ID" />
                  </div>
                  <div className="metric-sub mono" style={{ overflowWrap: "anywhere" }}>
                    Overlay: {result.custom_overlay_snapshot_id ?? "Not applied"}
                  </div>
                </div>
              </div>

              {compareCms && compareCustom && (
                <section className="sheet">
                  <div className="sheet-header">
                    <div>
                      <h3>Side-by-Side Comparison (2 Live API Requests)</h3>
                      <div className="muted">Identical claim input submitted independently with <span className="mono">apply_custom_overlay=false</span> and <span className="mono">true</span>.</div>
                    </div>
                  </div>
                  <div className="grid-2" style={{ marginBottom: 0 }}>
                    <div className="relation-plate" style={{ marginBottom: 0 }}>
                      <div className="section-overline">CMS Only (apply_custom_overlay: false)</div>
                      <div className="kv-rows">
                        <div className="kv-row">
                          <span className="muted">Status</span>
                          <StatusBadge value={compareCms.processing_status} />
                        </div>
                        <div className="kv-row">
                          <span className="muted">CMS Conflicts</span>
                          <span className="mono" style={{ fontWeight: 700 }}>{compareCms.summary_counts["total_conflicts"] ?? 0}</span>
                        </div>
                        <div className="kv-row">
                          <span className="muted">Custom Findings</span>
                          <span className="mono">0 (disabled)</span>
                        </div>
                        <div className="kv-row">
                          <span className="muted">CMS Snapshot</span>
                          <span className="mono">{compareCms.snapshot_id}</span>
                        </div>
                      </div>
                    </div>
                    <div className="relation-plate" style={{ marginBottom: 0, borderColor: "var(--forest-line)", background: "var(--forest-tint)" }}>
                      <div className="section-overline" style={{ color: "var(--forest)" }}>CMS + Published Custom Rules (true)</div>
                      <div className="kv-rows">
                        <div className="kv-row">
                          <span className="muted">Status</span>
                          <StatusBadge value={compareCustom.processing_status} />
                        </div>
                        <div className="kv-row">
                          <span className="muted">CMS Conflicts (unchanged)</span>
                          <span className="mono" style={{ fontWeight: 700 }}>{compareCustom.summary_counts["total_conflicts"] ?? 0}</span>
                        </div>
                        <div className="kv-row">
                          <span className="muted">Custom Findings (additive)</span>
                          <span className="mono" style={{ fontWeight: 700, color: "var(--forest)" }}>+{compareCustom.custom_findings.length}</span>
                        </div>
                        <div className="kv-row">
                          <span className="muted">Overlay Snapshot</span>
                          <span className="mono">{compareCustom.custom_overlay_snapshot_id ?? "—"} (v{compareCustom.custom_overlay_version ?? 0})</span>
                        </div>
                      </div>
                    </div>
                  </div>
                </section>
              )}

              {/* Official CMS Findings Panel */}
              <section className="sheet">
                <div className="sheet-header">
                  <div>
                    <h3>Official CMS Findings</h3>
                    <div className="muted mono">Snapshot: {result.snapshot_id} · Quarter: {result.selected_quarter ?? "—"} · Mode: {result.resolution_mode ?? "—"}</div>
                  </div>
                  <span className="badge badge-sage">official_cms</span>
                </div>
                {activeCmsExplanations.length === 0 ? (
                  <div className="empty-state" style={{ padding: "16px 14px" }}>
                    No official CMS conflicts or explanations emitted for this claim.
                  </div>
                ) : (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Type</th>
                          <th>Rule ID</th>
                          <th>Outcome</th>
                          <th>Lines</th>
                          <th>Reason</th>
                        </tr>
                      </thead>
                      <tbody>
                        {activeCmsExplanations.slice(0, 12).map((ex, idx) => (
                          <tr key={idx}>
                            <td className="mono">{String(ex["edit_type"] ?? "—")}</td>
                            <td className="mono">{String(ex["rule_id"] ?? "—")}</td>
                            <td><StatusBadge value={String(ex["outcome"] ?? "—")} /></td>
                            <td className="mono">{Array.isArray(ex["affected_line_ids"]) ? (ex["affected_line_ids"] as string[]).join(", ") : "—"}</td>
                            <td>{String(ex["reason"] ?? ex["explanation"] ?? "—")}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              {/* Published Custom Rule Findings Panel */}
              <section className="sheet">
                <div className="sheet-header">
                  <div>
                    <h3>Published Custom Rule Findings</h3>
                    <div className="muted mono">
                      {result.custom_overlay_applied
                        ? `Overlay Snapshot: ${result.custom_overlay_snapshot_id} (v${result.custom_overlay_version})`
                        : "Custom overlay evaluation was disabled for this request"}
                    </div>
                  </div>
                  <span className="badge badge-forest">custom_user_authored</span>
                </div>

                {!result.custom_overlay_applied ? (
                  <div className="empty-state" style={{ padding: "16px 14px" }}>
                    Evaluation ran in <strong>CMS Only</strong> mode (<span className="mono">apply_custom_overlay: false</span>). Select Mode B to include published custom rules.
                  </div>
                ) : result.custom_findings.length === 0 ? (
                  <div className="empty-state" style={{ padding: "16px 14px" }}>
                    {activeOverlay && activeOverlay.rule_count === 0
                      ? "Active published overlay is empty (0 staged custom rules). No custom findings fired."
                      : "Custom overlay evaluated cleanly — 0 published custom rules matched this claim."}
                  </div>
                ) : (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Type</th>
                          <th>Rule / Version</th>
                          <th>Codes &amp; Lines</th>
                          <th>Outcome</th>
                          <th>Provenance &amp; Hash</th>
                        </tr>
                      </thead>
                      <tbody>
                        {result.custom_findings.map((cf, idx) => (
                          <tr key={`${cf.rule_id}-${idx}`}>
                            <td className="mono">{cf.edit_type}</td>
                            <td>
                              <div className="mono" style={{ fontWeight: 600 }}>{cf.rule_key}</div>
                              <div className="mono muted" style={{ fontSize: 11 }}>{cf.version_id}</div>
                            </td>
                            <td>
                              <div className="mono">{cf.procedure_codes.join(" → ")}</div>
                              <div className="muted mono" style={{ fontSize: 11 }}>Lines: {cf.affected_line_ids.join(", ")}</div>
                            </td>
                            <td><StatusBadge value={cf.outcome} /></td>
                            <td>
                              <span className="badge badge-forest">{cf.provenance}</span>
                              <div className="mono muted" style={{ fontSize: 10.5, marginTop: 4 }} title={cf.payload_sha256}>
                                {cf.payload_sha256.slice(0, 14)}…
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

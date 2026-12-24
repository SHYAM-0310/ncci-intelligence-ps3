import { useCallback, useEffect, useState } from "react";
import { ComparisonChart } from "../components/ComparisonChart";
import { ConfirmModal } from "../components/ConfirmModal";
import type { NavPage } from "../components/Layout";
import { LineageStepper, type LineageStep } from "../components/LineageStepper";
import { StatusBadge } from "../components/StatusBadge";
import { apiClient, ApiError } from "../services/apiClient";
import type {
  CustomRuleVersion,
  RuleCategory,
  SimulationClaim,
  SimulationResponse,
} from "../types/api";

interface SimulationPageProps {
  selectedRuleId: string | null;
  onSelectRule: (ruleKey: string) => void;
  onNavigate: (page: NavPage) => void;
  onOverlayChanged: () => void;
  onNotify: (kind: "success" | "error" | "info", message: string) => void;
}

const DEFAULT_SAMPLE_CLAIMS: SimulationClaim[] = [
  {
    claim_id: "DEMO-SIM-1",
    date_of_service: "2027-01-15",
    category: "practitioner",
    beneficiary_id: "BENE-DEMO-1",
    provider_id: "NPI-DEMO-1",
    lines: [
      { claim_line_id: "L1", procedure_code: "Z1001", units: 1 },
      { claim_line_id: "L2", procedure_code: "Z1002", units: 1 },
    ],
  },
  {
    claim_id: "DEMO-SIM-2",
    date_of_service: "2027-01-15",
    category: "practitioner",
    beneficiary_id: "BENE-DEMO-2",
    provider_id: "NPI-DEMO-1",
    lines: [{ claim_line_id: "L1", procedure_code: "Z9001", units: 4 }],
  },
];

export function SimulationPage({
  selectedRuleId,
  onSelectRule,
  onNavigate,
  onOverlayChanged,
  onNotify,
}: SimulationPageProps) {
  const [rules, setRules] = useState<CustomRuleVersion[]>([]);
  const [currentRule, setCurrentRule] = useState<CustomRuleVersion | null>(null);
  const [listLoading, setListLoading] = useState(true);
  const [category, setCategory] = useState<RuleCategory>("practitioner");
  const [simQuarter, setSimQuarter] = useState("");
  const [claimsJson, setClaimsJson] = useState(JSON.stringify(DEFAULT_SAMPLE_CLAIMS, null, 2));
  const [simResult, setSimResult] = useState<SimulationResponse | null>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [approveOpen, setApproveOpen] = useState(false);
  const [publishOpen, setPublishOpen] = useState(false);
  const [actor, setActor] = useState("reviewer_1");
  const [note, setNote] = useState("");

  const refreshRules = useCallback(async () => {
    setListLoading(true);
    setError(null);
    try {
      const list = await apiClient.listCustomRules({ limit: 100 });
      setRules(list.items);
      if (list.items.length === 0) {
        if (selectedRuleId) onSelectRule("");
        setCurrentRule(null);
        setSimResult(null);
        return;
      }
      const targetKey =
        selectedRuleId && list.items.some((r) => r.rule_key === selectedRuleId)
          ? selectedRuleId
          : list.items[0].rule_key;
      if (targetKey !== selectedRuleId) {
        onSelectRule(targetKey);
      }
      const detail = await apiClient.getCustomRule(targetKey);
      setCurrentRule(detail.current_version);
      setCategory(detail.current_version.category as RuleCategory);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load rule details.");
    } finally {
      setListLoading(false);
    }
  }, [selectedRuleId, onSelectRule]);

  useEffect(() => {
    void refreshRules();
  }, [refreshRules]);

  const handleSimulate = async () => {
    if (!selectedRuleId) return;
    setError(null);
    setNotice(null);
    setSimResult(null);

    let parsedClaims: SimulationClaim[];
    try {
      const raw = JSON.parse(claimsJson);
      if (!Array.isArray(raw) || raw.length === 0) {
        throw new Error("Claim sample must be a non-empty JSON array.");
      }
      if (raw.length > 500) {
        throw new Error("Claim sample exceeds backend limit of 500 claims per request.");
      }
      parsedClaims = raw as SimulationClaim[];
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid claims JSON.");
      return;
    }

    setBusy(true);
    try {
      const res = await apiClient.simulateRule(selectedRuleId, {
        category,
        claims: parsedClaims,
        simulation_quarter: simQuarter.trim() || null,
        actor: actor.trim() || "reviewer_1",
      });
      setSimResult(res);
      setNotice("Impact simulation completed (read-only). Review before/after deltas before approving.");
      onNotify("info", `Simulation ${res.simulation_id} completed`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Simulation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async () => {
    if (!currentRule) return;
    setBusy(true);
    setError(null);
    try {
      const approved = await apiClient.approveRule(currentRule.rule_key, {
        version_id: currentRule.version_id,
        approver: actor.trim() || "reviewer_1",
        confirmed: true,
        approval_note: note.trim() || undefined,
      });
      setCurrentRule(approved);
      setApproveOpen(false);
      setNote("");
      setNotice(`Approved ${approved.rule_key} as immutable version ${approved.version_id}. Ready for explicit publication.`);
      onNotify("success", `Approved ${approved.rule_key}`);
      await refreshRules();
    } catch (err) {
      setApproveOpen(false);
      setError(err instanceof ApiError ? err.detail : "Approval failed.");
    } finally {
      setBusy(false);
    }
  };

  const handlePublish = async () => {
    if (!currentRule) return;
    setBusy(true);
    setError(null);
    try {
      const pub = await apiClient.publishRule(currentRule.rule_key, {
        version_id: currentRule.version_id,
        publisher: actor.trim() || "publisher_1",
        confirmed: true,
        publish_note: note.trim() || undefined,
      });
      setPublishOpen(false);
      setNote("");
      setNotice(
        `Published ${pub.rule_key} (${pub.published_rule_version_id}) into overlay snapshot ${pub.overlay_snapshot.snapshot_id} (v${pub.overlay_snapshot.version}).`
      );
      onNotify("success", `Published overlay v${pub.overlay_snapshot.version}`);
      onOverlayChanged();
      await refreshRules();
    } catch (err) {
      setPublishOpen(false);
      setError(err instanceof ApiError ? err.detail : "Publication failed.");
    } finally {
      setBusy(false);
    }
  };

  const isApproved = currentRule?.status === "APPROVED";
  const isPublished = currentRule?.status === "PUBLISHED";
  const canApprove =
    currentRule !== null &&
    currentRule.status !== "APPROVED" &&
    currentRule.status !== "PUBLISHED" &&
    currentRule.status !== "REJECTED";

  const lifecycleSteps: LineageStep[] = [
    { id: "draft", label: "DRAFT", state: currentRule ? (currentRule.status === "DRAFT" ? "active" : "done") : "pending" },
    { id: "val", label: "VALIDATED", state: currentRule && ["VALIDATED", "SIMULATED", "APPROVED", "PUBLISHED"].includes(currentRule.status) ? "done" : "pending" },
    { id: "sim", label: "SIMULATED", state: simResult ? "active" : isApproved || isPublished ? "done" : "pending" },
    { id: "app", label: "APPROVED", state: isApproved ? "active" : isPublished ? "done" : "pending" },
    { id: "pub", label: "PUBLISHED", state: isPublished ? "done" : "pending" },
  ];

  const baseConflicts = simResult?.baseline_counts.total_conflicts ?? 0;
  const propConflicts = simResult?.proposed_counts.total_conflicts ?? 0;

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-eyebrow">Custom Rules · Step 3 of 3</div>
          <h2>Impact Analysis</h2>
          <p>Preview before/after outcomes on a sample of up to 500 claims comparing official CMS rules against your proposed rule, then approve and publish.</p>
        </div>
        <button type="button" className="btn btn-ghost" onClick={() => onNavigate("published")}>
          Release Management →
        </button>
      </div>

      <div className="lineage-stepper-bar">
        <LineageStepper steps={lifecycleSteps} ariaLabel="Rule lifecycle progression" />
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-success">{notice}</div>}

      <div className="studio-asymmetric">
        {/* LEFT COLUMN: Scenario Configuration */}
        <section className="sheet">
          <div className="sheet-header">
            <div>
              <h3>Scenario Configuration</h3>
              <div className="muted">Synthetic sample (≤ 500 claims)</div>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              {simResult && <span className="badge badge-stone mono">{simResult.duration_ms.toFixed(1)} ms</span>}
              <button type="button" className="btn btn-ghost" onClick={() => void refreshRules()} disabled={listLoading || busy}>
                Refresh
              </button>
            </div>
          </div>

          {listLoading ? (
            <div className="muted" style={{ padding: "8px 0" }}>Loading custom rules…</div>
          ) : rules.length === 0 ? (
            <div className="empty-state" style={{ padding: "18px 14px", marginBottom: 14 }}>
              <strong>No custom rules created yet</strong>
              The rule database is currently empty. Author a rule draft in Rule Studio before running impact analysis.
              <div className="btn-row" style={{ justifyContent: "center", marginTop: 12 }}>
                <button type="button" className="btn btn-primary" onClick={() => onNavigate("editor")}>
                  Open Rule Studio
                </button>
                <button type="button" className="btn" onClick={() => onNavigate("library")}>
                  Rule Library
                </button>
              </div>
            </div>
          ) : (
            <div className="field" style={{ marginBottom: 12 }}>
              <label htmlFor="sim-rule">Selected Custom Rule ({rules.length} available)</label>
              <select
                id="sim-rule"
                value={currentRule?.rule_key ?? ""}
                onChange={(e) => {
                  onSelectRule(e.target.value);
                  setSimResult(null);
                }}
              >
                {rules.map((r) => (
                  <option key={r.version_id} value={r.rule_key}>
                    {r.rule_key} · {r.rule_type} ({r.status})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="form-grid" style={{ marginBottom: 12 }}>
            <div className="field">
              <label htmlFor="sim-cat">Category</label>
              <select id="sim-cat" value={category} onChange={(e) => setCategory(e.target.value as RuleCategory)}>
                <option value="practitioner">practitioner</option>
                <option value="hospital">hospital</option>
                <option value="dme">dme</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="sim-q">Quarter Mode</label>
              <input id="sim-q" className="mono" value={simQuarter} onChange={(e) => setSimQuarter(e.target.value)} placeholder="Strict DOS" />
            </div>
          </div>

          <div className="field">
            <label htmlFor="sim-claims">Editable Synthetic Sample JSON (max 500)</label>
            <textarea
              id="sim-claims"
              className="code-editor"
              value={claimsJson}
              onChange={(e) => setClaimsJson(e.target.value)}
            />
          </div>

          <div className="btn-row">
            <button type="button" className="btn btn-primary" style={{ width: "100%" }} onClick={() => void handleSimulate()} disabled={!currentRule || busy || listLoading}>
              {busy ? "Running Simulation…" : "Run Impact Simulation"}
            </button>
          </div>

          {currentRule && (
            <div className="muted" style={{ marginTop: 12, display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              <span>Version:</span>
              <span className="mono">{currentRule.version_id}</span>
              <StatusBadge value={currentRule.status} />
            </div>
          )}
        </section>

        {/* RIGHT COLUMN: Before / After Outcome Story */}
        <div>
          {!simResult ? (
            <section className="sheet">
              <div className="sheet-header">
                <h3>Before / After Outcome Preview</h3>
                <span className="badge badge-stone">Awaiting Run</span>
              </div>
              <p className="muted" style={{ marginTop: 0 }}>
                Impact Analysis executes the same claim sample twice against the pinned CMS snapshot: once on the unmodified CMS baseline, and once with your proposed custom rule overlaid temporarily.
              </p>
              <div className="check-list">
                <div className="check-item">
                  <span className="check-icon">1</span>
                  <div>
                    <div className="check-title">CMS Baseline Run</div>
                    <div className="check-desc">Official NCCI PTP &amp; MUE tables only — read-only and unmodified.</div>
                  </div>
                </div>
                <div className="check-item">
                  <span className="check-icon">2</span>
                  <div>
                    <div className="check-title">Proposed Overlay Run</div>
                    <div className="check-desc">Evaluates your draft rule alongside CMS rules in memory without publishing.</div>
                  </div>
                </div>
                <div className="check-item">
                  <span className="check-icon">3</span>
                  <div>
                    <div className="check-title">Adjudication Diff &amp; Unresolved Audit</div>
                    <div className="check-desc">Surfaces newly triggered edits, changed claim statuses, and missing-data findings.</div>
                  </div>
                </div>
              </div>
            </section>
          ) : (
            <>
              <div className="metric-strip-4">
                <div className="metric-cell">
                  <div className="metric-label">Claims / Lines</div>
                  <div className="metric-value">{simResult.claims_evaluated} / {simResult.lines_evaluated}</div>
                  <div className="metric-sub">Failed: {simResult.failed_claims}</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">Affected</div>
                  <div className="metric-value">{simResult.affected_claims} / {simResult.affected_lines}</div>
                  <div className="metric-sub">Changed: {simResult.changed_outcomes}</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">New Custom Edit</div>
                  <div className="metric-value forest">+{simResult.newly_detected_edits}</div>
                  <div className="metric-sub">Removed: {simResult.removed_edits}</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">New Unresolved</div>
                  <div className={`metric-value${simResult.newly_unresolved_evaluations > 0 ? " copper" : ""}`}>
                    {simResult.newly_unresolved_evaluations}
                  </div>
                  <div className="metric-sub">CMS unchanged: {simResult.unchanged_edits}</div>
                </div>
              </div>

              <section className="sheet">
                <div className="sheet-header">
                  <div>
                    <h3>Baseline vs. Proposed Comparison</h3>
                    <div className="muted mono">{simResult.simulation_id} · CMS {simResult.cms_snapshot_id}</div>
                  </div>
                </div>
                <ComparisonChart
                  baselineCount={baseConflicts}
                  proposedCount={propConflicts}
                  baselineLabel="CMS Baseline (Read-Only)"
                  proposedLabel="Proposed (CMS + Overlay)"
                />
              </section>

              <section className="sheet">
                <div className="sheet-header">
                  <h3>Per-Claim Adjudication Diff</h3>
                  <span className="muted">{simResult.per_claim_summaries.length} claims evaluated</span>
                </div>
                {simResult.warnings.length > 0 && (
                  <div className="alert alert-warning">
                    <strong>Warnings:</strong> {simResult.warnings.join(" ")}
                  </div>
                )}
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Claim ID</th>
                        <th>Adjudication Delta</th>
                        <th>Unchanged CMS</th>
                        <th>Custom New</th>
                        <th>Unresolved</th>
                      </tr>
                    </thead>
                    <tbody>
                      {simResult.per_claim_summaries.map((s, idx) => (
                        <tr key={`${s.claim_id ?? "clm"}-${idx}`}>
                          <td className="mono">{s.claim_id ?? "—"}</td>
                          <td>
                            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                              <StatusBadge value={s.baseline_status} />
                              <span className="subtle">→</span>
                              <StatusBadge value={s.proposed_status} />
                            </span>
                          </td>
                          <td className="mono">{s.unchanged_cms_edits}</td>
                          <td className="mono" style={{ color: s.custom_new_edits > 0 ? "var(--forest)" : undefined, fontWeight: s.custom_new_edits > 0 ? 700 : 400 }}>
                            {s.custom_new_edits > 0 ? `+${s.custom_new_edits}` : "0"}
                          </td>
                          <td className="mono">{s.custom_new_unresolved}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {simResult.limitations.length > 0 && (
                  <div className="muted" style={{ marginTop: 12, fontSize: 11.5 }}>
                    <strong>Limitations:</strong> {simResult.limitations.join(" ")}
                  </div>
                )}
              </section>
            </>
          )}
        </div>
      </div>

      {/* Calm Staged Governance Bar */}
      <div className="governance-bar">
        <div className="governance-note">
          Simulation is read-only and never modifies live adjudication or official CMS tables.
        </div>
        <div className="btn-row" style={{ marginTop: 0 }}>
          <button type="button" className="btn" disabled={!canApprove || busy} onClick={() => setApproveOpen(true)}>
            Approve Version
          </button>
          <button type="button" className="btn btn-danger-outline" disabled={!isApproved || busy} onClick={() => setPublishOpen(true)}>
            Publish to Overlay
          </button>
          <button type="button" className="btn btn-ghost" onClick={() => onNavigate("published")}>
            Release Management →
          </button>
        </div>
      </div>

      <ConfirmModal
        open={approveOpen}
        title="Confirm Rule Approval"
        description={
          currentRule
            ? `Explicitly approve rule ${currentRule.rule_key} (version ${currentRule.version_id})? Requires non-stale validation and simulation evidence for the active CMS snapshot.`
            : ""
        }
        confirmLabel="Confirm Approve"
        confirmVariant="success"
        actorLabel="Approver Name"
        actorValue={actor}
        onActorChange={setActor}
        noteLabel="Approval Note (optional)"
        noteValue={note}
        onNoteChange={setNote}
        busy={busy}
        onCancel={() => setApproveOpen(false)}
        onConfirm={() => void handleApprove()}
      />

      <ConfirmModal
        open={publishOpen}
        title="Confirm Overlay Publication"
        description={
          currentRule
            ? `Publish APPROVED rule ${currentRule.rule_key} (version ${currentRule.version_id}) into a new immutable custom overlay snapshot? Official CMS rules remain untouched.`
            : ""
        }
        confirmLabel="Confirm Publish"
        confirmVariant="danger"
        actorLabel="Publisher Name"
        actorValue={actor}
        onActorChange={setActor}
        noteLabel="Publication Note (optional)"
        noteValue={note}
        onNoteChange={setNote}
        busy={busy}
        onCancel={() => setPublishOpen(false)}
        onConfirm={() => void handlePublish()}
      />
    </div>
  );
}

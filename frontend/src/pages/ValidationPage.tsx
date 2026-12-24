import { useCallback, useEffect, useState } from "react";
import type { NavPage } from "../components/Layout";
import { StatusBadge } from "../components/StatusBadge";
import { apiClient, ApiError } from "../services/apiClient";
import type { ConflictFinding, CustomRuleVersion, ValidationResponse } from "../types/api";

interface ValidationPageProps {
  selectedRuleId: string | null;
  onSelectRule: (ruleKey: string) => void;
  onNavigate: (page: NavPage) => void;
  onNotify: (kind: "success" | "error" | "info", message: string) => void;
}

const CHECK_SUITE = [
  { title: "CMS PTP Pair & Duplicate Check", desc: "Detects exact duplicates and overlapping procedure pairs against official NCCI tables." },
  { title: "Modifier Indicator Conflict", desc: "Flags contradictory bypass indicators (0, 1, 9) across identical code pairs." },
  { title: "MUE Threshold & MAI Clash", desc: "Verifies unit limits and adjudication indicators (MAI 1, 2, 3) against CMS baselines." },
  { title: "Effective Date Span & Quarter Gate", desc: "Blocks overlapping date ranges and prevents unsafe assumptions for missing historical eras." },
];

function FindingList({ title, findings }: { title: string; findings: ConflictFinding[] }) {
  if (findings.length === 0) return null;
  return (
    <div style={{ marginTop: 18 }}>
      <div className="section-overline">{title} ({findings.length})</div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Severity</th>
              <th>Type</th>
              <th>Source</th>
              <th>Reference</th>
              <th>Explanation</th>
            </tr>
          </thead>
          <tbody>
            {findings.map((f, idx) => (
              <tr key={`${f.conflict_type}-${idx}`}>
                <td><StatusBadge value={f.severity} /></td>
                <td className="mono">{f.conflict_type}</td>
                <td>{f.existing_rule_source}</td>
                <td className="mono">{f.existing_rule_ref}</td>
                <td>{f.message}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function ValidationPage({ selectedRuleId, onSelectRule, onNavigate, onNotify }: ValidationPageProps) {
  const [rules, setRules] = useState<CustomRuleVersion[]>([]);
  const [result, setResult] = useState<ValidationResponse | null>(null);
  const [listLoading, setListLoading] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadList = useCallback(async () => {
    setListLoading(true);
    setError(null);
    try {
      const res = await apiClient.listCustomRules({ limit: 100 });
      setRules(res.items);
      if (res.items.length === 0) {
        if (selectedRuleId) onSelectRule("");
        setResult(null);
      } else if (!selectedRuleId || !res.items.some((r) => r.rule_key === selectedRuleId)) {
        onSelectRule(res.items[0].rule_key);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load rules.");
    } finally {
      setListLoading(false);
    }
  }, [selectedRuleId, onSelectRule]);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  const activeRuleKey = rules.some((r) => r.rule_key === selectedRuleId) ? selectedRuleId : null;

  const runValidation = async () => {
    if (!activeRuleKey) return;
    setLoading(true);
    setError(null);
    setResult(null);
    try {
      const res = await apiClient.validateRule(activeRuleKey);
      setResult(res);
      onNotify(res.is_valid ? "success" : "error", `Validation: ${res.validation_status}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Validation request failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-eyebrow">Custom Rules · Step 2 of 3</div>
          <h2>Validation Center</h2>
          <p>Check draft rules for duplicates or conflicts against official CMS NCCI tables and existing custom rules.</p>
        </div>
        <button type="button" className="btn" onClick={() => void loadList()} disabled={listLoading}>
          Refresh
        </button>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="studio-asymmetric">
        {/* LEFT COLUMN: Rule Selector + Deterministic Check Suite */}
        <section className="sheet">
          <div className="sheet-header">
            <h3>Target Rule</h3>
            <span className="badge badge-stone">Read-Only</span>
          </div>

          {listLoading ? (
            <div className="muted" style={{ padding: "8px 0" }}>Loading custom rules…</div>
          ) : rules.length === 0 ? (
            <div className="empty-state" style={{ padding: "18px 14px" }}>
              <strong>No custom rules created yet</strong>
              The rule database is currently empty. Create your first custom rule draft in Rule Studio to run validation checks.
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
            <>
              <div className="field">
                <label htmlFor="val-rule">Select Custom Rule ({rules.length} available)</label>
                <select
                  id="val-rule"
                  value={activeRuleKey ?? ""}
                  onChange={(e) => {
                    onSelectRule(e.target.value);
                    setResult(null);
                  }}
                >
                  {rules.map((r) => (
                    <option key={r.version_id} value={r.rule_key}>
                      {r.rule_key} · {r.rule_type} ({r.quarter}, {r.status})
                    </option>
                  ))}
                </select>
              </div>

              <div className="btn-row">
                <button type="button" className="btn btn-primary" style={{ width: "100%" }} onClick={() => void runValidation()} disabled={!activeRuleKey || loading}>
                  {loading ? "Running Checks…" : "Run Validation"}
                </button>
              </div>
            </>
          )}

          <div style={{ marginTop: 18 }}>
            <div className="section-overline">Deterministic Check Suite</div>
            <div className="check-list" style={{ marginTop: 0 }}>
              {CHECK_SUITE.map((c, idx) => (
                <div key={c.title} className="check-item">
                  <span className="check-icon" aria-hidden="true">{String(idx + 1).padStart(2, "0")}</span>
                  <div>
                    <div className="check-title">{c.title}</div>
                    <div className="check-desc">{c.desc}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* RIGHT COLUMN: Verdict & Findings */}
        <div>
          {!result ? (
            <section className="sheet">
              <div className="sheet-header">
                <h3>Validation Verdict</h3>
                <span className="badge badge-stone">Pending Run</span>
              </div>
              <div className="empty-state" style={{ padding: "48px 24px" }}>
                <strong>Select a rule draft and run validation</strong>
                Results will display exact duplicates, blocking conflicts, warnings, and the exact CMS snapshot checked.
              </div>
            </section>
          ) : (
            <>
              <div className="metric-strip-4">
                <div className="metric-cell">
                  <div className="metric-label">Overall Status</div>
                  <div style={{ marginTop: 8 }}><StatusBadge value={result.validation_status} /></div>
                  <div className="metric-sub mono">{result.version_id}</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">Exact Duplicates</div>
                  <div className={`metric-value${result.exact_duplicates.length > 0 ? " copper" : ""}`}>
                    {result.exact_duplicates.length}
                  </div>
                  <div className="metric-sub">CMS &amp; custom store</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">Blocking Conflicts</div>
                  <div className={`metric-value${result.conflicts.length > 0 ? " oxblood" : " forest"}`}>
                    {result.conflicts.length}
                  </div>
                  <div className="metric-sub">Must resolve before publish</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">Warnings</div>
                  <div className={`metric-value${result.warnings.length > 0 ? " copper" : ""}`}>
                    {result.warnings.length}
                  </div>
                  <div className="metric-sub">Reversed pairs / overlaps</div>
                </div>
              </div>

              <section className="sheet">
                <div className="sheet-header">
                  <div>
                    <h3>Detailed Findings</h3>
                    <div className="muted mono">Checked CMS Snapshot: {result.checked_cms_snapshot_id ?? "UNAVAILABLE"}</div>
                  </div>
                  {result.is_valid && (
                    <button type="button" className="btn btn-forest" onClick={() => onNavigate("simulation")}>
                      Proceed to Impact Analysis →
                    </button>
                  )}
                </div>

                <div className={`alert ${result.is_valid ? (result.warnings.length > 0 ? "alert-warning" : "alert-success") : "alert-error"}`}>
                  {result.summary}
                  {!result.historical_data_available && (
                    <div style={{ marginTop: 6 }}>
                      <strong>Historical Data Limitation:</strong> CMS rule tables for the requested quarter are unavailable. Missing data is treated as blocking, never safe.
                    </div>
                  )}
                </div>

                {result.schema_errors.length > 0 && (
                  <div className="alert alert-error">
                    <strong>Schema Errors:</strong> {result.schema_errors.join("; ")}
                  </div>
                )}

                <FindingList title="Exact Duplicates" findings={result.exact_duplicates} />
                <FindingList title="Blocking Conflicts" findings={result.conflicts} />
                <FindingList title="Warnings" findings={result.warnings} />
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

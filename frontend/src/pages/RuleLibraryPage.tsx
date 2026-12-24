import { useCallback, useEffect, useState } from "react";
import type { NavPage } from "../components/Layout";
import { SkeletonLine } from "../components/Skeleton";
import { StatusBadge } from "../components/StatusBadge";
import { apiClient, ApiError } from "../services/apiClient";
import type {
  CustomRuleStatus,
  CustomRuleType,
  CustomRuleVersion,
  MUECustomPayload,
  PTPCustomPayload,
} from "../types/api";

interface RuleLibraryPageProps {
  selectedRuleId: string | null;
  onSelectRule: (ruleKey: string) => void;
  onNavigate: (page: NavPage) => void;
}

function formatCodes(v: CustomRuleVersion): string {
  if (v.rule_type === "PTP_CUSTOM") {
    const p = v.payload as PTPCustomPayload;
    return `${p.column_1} → ${p.column_2} (mod ${p.modifier_indicator})`;
  }
  const m = v.payload as MUECustomPayload;
  return `${m.procedure_code} (MUE ${m.mue_value}, MAI ${m.mai_code})`;
}

export function RuleLibraryPage({ selectedRuleId, onSelectRule, onNavigate }: RuleLibraryPageProps) {
  const [items, setItems] = useState<CustomRuleVersion[]>([]);
  const [total, setTotal] = useState(0);
  const [filterType, setFilterType] = useState<CustomRuleType | "">("");
  const [filterStatus, setFilterStatus] = useState<CustomRuleStatus | "">("");
  const [filterQuarter, setFilterQuarter] = useState("");
  const [filterCode, setFilterCode] = useState("");
  const [versions, setVersions] = useState<CustomRuleVersion[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const hasFilters = Boolean(filterType || filterStatus || filterQuarter.trim() || filterCode.trim());

  const loadRules = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.listCustomRules({
        rule_type: filterType,
        status: filterStatus,
        quarter: filterQuarter.trim() || undefined,
        procedure_code: filterCode.trim() || undefined,
        limit: 100,
      });
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load rule library.");
    } finally {
      setLoading(false);
    }
  }, [filterType, filterStatus, filterQuarter, filterCode]);

  useEffect(() => {
    void loadRules();
  }, [loadRules]);

  useEffect(() => {
    if (!selectedRuleId) {
      setVersions([]);
      return;
    }
    apiClient
      .getRuleVersions(selectedRuleId)
      .then((res) => setVersions(res.versions))
      .catch(() => setVersions([]));
  }, [selectedRuleId]);

  const clearFilters = () => {
    setFilterType("");
    setFilterStatus("");
    setFilterQuarter("");
    setFilterCode("");
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-eyebrow">Custom Rules</div>
          <h2>Rule Library</h2>
          <p>Browse your custom-authored rules and version history. Official read-only CMS rules are under CMS Reference.</p>
        </div>
        <div className="btn-row" style={{ marginTop: 0 }}>
          <button type="button" className="btn btn-primary" onClick={() => onNavigate("editor")}>
            New Rule
          </button>
          <button type="button" className="btn" onClick={() => void loadRules()} disabled={loading}>
            Refresh
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <section className="sheet-open" style={{ paddingTop: 14, paddingBottom: 18 }}>
        <div className="form-grid-4">
          <div className="field">
            <label htmlFor="f-type">Rule Type</label>
            <select id="f-type" value={filterType} onChange={(e) => setFilterType(e.target.value as CustomRuleType | "")}>
              <option value="">All types</option>
              <option value="PTP_CUSTOM">PTP_CUSTOM</option>
              <option value="MUE_CUSTOM">MUE_CUSTOM</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="f-status">Status</label>
            <select id="f-status" value={filterStatus} onChange={(e) => setFilterStatus(e.target.value as CustomRuleStatus | "")}>
              <option value="">All statuses</option>
              <option value="DRAFT">DRAFT</option>
              <option value="VALIDATED">VALIDATED</option>
              <option value="SIMULATED">SIMULATED</option>
              <option value="APPROVED">APPROVED</option>
              <option value="PUBLISHED">PUBLISHED</option>
              <option value="ROLLED_BACK">ROLLED_BACK</option>
              <option value="REJECTED">REJECTED</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="f-q">Quarter</label>
            <input id="f-q" className="mono" value={filterQuarter} onChange={(e) => setFilterQuarter(e.target.value)} placeholder="e.g. 2027_Q1" />
          </div>
          <div className="field">
            <label htmlFor="f-code">Procedure Code</label>
            <input id="f-code" className="mono" value={filterCode} onChange={(e) => setFilterCode(e.target.value)} placeholder="e.g. Z1001" />
          </div>
        </div>
      </section>

      <section className="sheet">
        <div className="sheet-header">
          <div>
            <h3>Custom Rules</h3>
            <div className="muted">Isolated user-authored rules · Official CMS baseline is in CMS Reference</div>
          </div>
          <span className="badge badge-stone mono">{total} {total === 1 ? "rule" : "rules"}</span>
        </div>

        {loading ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <SkeletonLine height={32} />
            <SkeletonLine height={32} />
            <SkeletonLine height={32} />
          </div>
        ) : items.length === 0 ? (
          <div className="empty-state">
            <strong>{hasFilters ? "No rules match the current filters" : "No custom rules authored yet"}</strong>
            {hasFilters
              ? "Try broadening or clearing your filter criteria to see available drafts."
              : "This library stores only custom rules you create (official 9.02M PTP and 67.1K MUE CMS rules are already loaded under CMS Reference). Create your first draft in Rule Studio."}
            <div className="btn-row" style={{ justifyContent: "center", marginTop: 12 }}>
              {hasFilters ? (
                <button type="button" className="btn" onClick={clearFilters}>
                  Clear Filters
                </button>
              ) : (
                <>
                  <button type="button" className="btn btn-primary" onClick={() => onNavigate("editor")}>
                    Open Rule Studio
                  </button>
                  <button type="button" className="btn" onClick={() => onNavigate("cms")}>
                    View CMS Reference
                  </button>
                </>
              )}
            </div>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Rule ID</th>
                  <th>Type</th>
                  <th>Rule Relationship</th>
                  <th>Category / Quarter</th>
                  <th>Status</th>
                  <th>Current Version</th>
                  <th>Created (UTC)</th>
                </tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr
                    key={r.version_id}
                    className={`clickable${selectedRuleId === r.rule_key ? " selected" : ""}`}
                    onClick={() => onSelectRule(r.rule_key)}
                  >
                    <td className="mono">{r.rule_key}</td>
                    <td>{r.rule_type}</td>
                    <td className="mono">{formatCodes(r)}</td>
                    <td className="mono">{r.category} / {r.quarter}</td>
                    <td><StatusBadge value={r.status} /></td>
                    <td className="mono">{r.version_id} (v{r.version_number})</td>
                    <td className="mono">{r.created_at_utc.slice(0, 19)}Z</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {selectedRuleId && (
        <section className="sheet">
          <div className="sheet-header">
            <div>
              <h3>Version Lineage — <span className="mono">{selectedRuleId}</span></h3>
              <div className="muted">Append-only immutable history</div>
            </div>
            <div className="btn-row" style={{ marginTop: 0 }}>
              <button type="button" className="btn btn-primary" onClick={() => onNavigate("validation")}>
                Validate
              </button>
              <button type="button" className="btn" onClick={() => onNavigate("simulation")}>
                Impact Analysis
              </button>
            </div>
          </div>
          {versions.length === 0 ? (
            <div className="empty-state">No version records found.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Ver</th>
                    <th>Version ID</th>
                    <th>Parent Version</th>
                    <th>Status</th>
                    <th>Author</th>
                    <th>Payload SHA-256</th>
                    <th>Created (UTC)</th>
                  </tr>
                </thead>
                <tbody>
                  {versions.map((v) => (
                    <tr key={v.version_id}>
                      <td className="mono">v{v.version_number}</td>
                      <td className="mono">{v.version_id}</td>
                      <td className="mono">{v.parent_version_id ?? "—"}</td>
                      <td><StatusBadge value={v.status} /></td>
                      <td>{v.author}</td>
                      <td className="mono" title={v.payload_sha256}>{v.payload_sha256.slice(0, 16)}…</td>
                      <td className="mono">{v.created_at_utc.slice(0, 19)}Z</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}

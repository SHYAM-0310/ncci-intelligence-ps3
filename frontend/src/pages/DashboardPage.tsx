import { useCallback, useEffect, useState } from "react";
import { BenchmarkChart, type BenchmarkSeriesItem } from "../components/BenchmarkChart";
import { CopyableMono } from "../components/CopyableMono";
import type { NavPage } from "../components/Layout";
import { StatusBadge } from "../components/StatusBadge";
import { apiClient, ApiError } from "../services/apiClient";
import type {
  ActiveRuleBundleResponse,
  CustomRuleVersion,
  OverlaySnapshot,
} from "../types/api";

interface DashboardPageProps {
  onNavigate: (page: NavPage) => void;
  onSelectRule: (ruleKey: string) => void;
}

// Verified Phase D benchmark artifacts (docs/benchmarks/phase_d_1m_sparse_run{1,2}.json).
// Verbose mode is strictly labeled as projected from the 100K run (7.01s), NOT measured at 1M.
const BENCHMARK_SERIES: BenchmarkSeriesItem[] = [
  {
    id: "sparse-1",
    label: "Sparse Run 1 — 40.0963s (Measured)",
    sublabel: "24,940 lines/sec · RSS 3,089.5 MB",
    seconds: 40.0963,
    kind: "measured-primary",
  },
  {
    id: "sparse-2",
    label: "Sparse Run 2 — 40.4136s (Measured)",
    sublabel: "24,744 lines/sec · RSS 3,078.5 MB",
    seconds: 40.4136,
    kind: "measured-secondary",
  },
  {
    id: "verbose-proj",
    label: "Verbose — 70.15s (Projected from 100K)",
    sublabel: "Not measured at 1M",
    seconds: 70.15,
    kind: "projected",
  },
];

export function DashboardPage({ onNavigate, onSelectRule }: DashboardPageProps) {
  const [rules, setRules] = useState<CustomRuleVersion[]>([]);
  const [totalRules, setTotalRules] = useState<number | null>(null);
  const [activeOverlay, setActiveOverlay] = useState<OverlaySnapshot | null>(null);
  const [publications, setPublications] = useState<OverlaySnapshot[]>([]);
  const [cmsActive, setCmsActive] = useState<ActiveRuleBundleResponse | null>(null);
  const [cmsUnavailable, setCmsUnavailable] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setCmsUnavailable(false);
    const [listRes, activeRes, pubsRes, cmsRes] = await Promise.allSettled([
      apiClient.listCustomRules({ limit: 200 }),
      apiClient.getActivePublication(),
      apiClient.listPublications(),
      apiClient.getCmsActive(),
    ]);

    if (listRes.status === "fulfilled") {
      setRules(listRes.value.items);
      setTotalRules(listRes.value.total);
    }
    if (activeRes.status === "fulfilled") {
      setActiveOverlay(activeRes.value);
    }
    if (pubsRes.status === "fulfilled") {
      setPublications(pubsRes.value.publications);
    }
    if (cmsRes.status === "fulfilled") {
      setCmsActive(cmsRes.value);
    } else if (cmsRes.reason instanceof ApiError && cmsRes.reason.status === 503) {
      setCmsActive(null);
      setCmsUnavailable(true);
    }

    const nonCmsErrors = [listRes, activeRes, pubsRes].filter(
      (r): r is PromiseRejectedResult => r.status === "rejected"
    );
    if (nonCmsErrors.length > 0) {
      const first = nonCmsErrors[0].reason;
      setError(first instanceof ApiError ? first.detail : "Failed to load overview data.");
    } else if (cmsRes.status === "rejected" && !(cmsRes.reason instanceof ApiError && cmsRes.reason.status === 503)) {
      const reason = cmsRes.reason;
      setError(reason instanceof ApiError ? reason.detail : "Failed to load CMS baseline.");
    }

    setLoading(false);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const countByStatus = (st: string) => rules.filter((r) => r.status === st).length;

  const pipelineNodes = [
    { label: "Total Rules", value: totalRules ?? 0, overlay: false },
    { label: "Draft", value: totalRules !== null ? countByStatus("DRAFT") : 0, overlay: false },
    { label: "Validated", value: totalRules !== null ? countByStatus("VALIDATED") : 0, overlay: false },
    { label: "Approved", value: totalRules !== null ? countByStatus("APPROVED") : 0, overlay: false },
    { label: "Published Overlay", value: activeOverlay ? activeOverlay.rule_count : 0, overlay: true },
  ];

  return (
    <div>
      {/* Compact Enterprise Page Header */}
      <div className="page-header">
        <div>
          <div className="page-eyebrow">Operations</div>
          <h1>Overview</h1>
          <p>
            Official CMS NCCI PTP &amp; MUE adjudication paired with isolated, versioned custom rule governance.
            Custom rules remain separate and apply only when explicitly opted in.
          </p>
        </div>
        <div className="btn-row" style={{ marginTop: 0 }}>
          <button type="button" className="btn btn-primary" onClick={() => onNavigate("adjudicate")}>
            Check a Claim
          </button>
          <button type="button" className="btn" onClick={() => onNavigate("editor")}>
            New Custom Rule
          </button>
          <button type="button" className="btn btn-ghost" onClick={() => void load()} disabled={loading}>
            Refresh
          </button>
        </div>
      </div>

      {/* 4 Scannable KPI Summary Cards */}
      <section className="overview-kpis" aria-label="Key system metrics">
        <div className="kpi-card">
          <div className="kpi-card-top">
            <span className="kpi-card-label">1M Sparse Benchmark</span>
            <span className="delta-tag">PASS · &lt;60s</span>
          </div>
          <div className="kpi-card-value primary">40.10s</div>
          <div className="kpi-card-sub">24,940 lines/sec · 0 failed claims</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-card-top">
            <span className="kpi-card-label">Official CMS PTP Rows</span>
            <span className={`badge ${cmsUnavailable ? "badge-copper" : "badge-stone"}`}>
              {cmsUnavailable ? "Demo · Not Loaded" : "Read-Only"}
            </span>
          </div>
          <div className="kpi-card-value">
            {cmsActive ? cmsActive.total_ptp_rows.toLocaleString() : loading ? "—" : "N/A"}
          </div>
          <div className="kpi-card-sub">
            {cmsActive
              ? cmsActive.loaded_quarters.join(", ")
              : cmsUnavailable
              ? "Run locally for 9.02M licensed PTP rows"
              : "4 full tables across 2 quarters"}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-card-top">
            <span className="kpi-card-label">Official CMS MUE Rows</span>
            <span className={`badge ${cmsUnavailable ? "badge-copper" : "badge-stone"}`}>
              {cmsUnavailable ? "Demo · Not Loaded" : "Read-Only"}
            </span>
          </div>
          <div className="kpi-card-value">
            {cmsActive ? cmsActive.total_mue_rows.toLocaleString() : loading ? "—" : "N/A"}
          </div>
          <div className="kpi-card-sub">
            {cmsUnavailable
              ? "Run locally for 67.1K licensed MUE rows"
              : "Practitioner, Hospital & DME (6 tables)"}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-card-top">
            <span className="kpi-card-label">Active Custom Overlay</span>
            {activeOverlay && <span className="badge badge-sage mono">v{activeOverlay.version}</span>}
          </div>
          <div className="kpi-card-value">
            {activeOverlay ? activeOverlay.rule_count : loading ? "—" : "0"}
          </div>
          <div className="kpi-card-sub">
            {activeOverlay && activeOverlay.rule_count > 0
              ? `${totalRules ?? 0} total custom rules authored`
              : "No custom rules live yet (opt-in only)"}
          </div>
        </div>
      </section>

      {error && <div className="alert alert-error">{error}</div>}

      {/* Flagship SVG Throughput Benchmark */}
      <section className="sheet">
        <div className="sheet-header">
          <div>
            <div className="section-overline" style={{ marginBottom: 4 }}>Performance Verification</div>
            <h3>1,000,000 Claim-Line Throughput Benchmark</h3>
            <div className="muted" style={{ marginTop: 4 }}>
              Measured across 270,251 synthetic claims (1,000,000 lines) · Cold load, pre-warm &amp; full JSON serialization excluded
            </div>
          </div>
          <StatusBadge value="PASS" />
        </div>
        <BenchmarkChart items={BENCHMARK_SERIES} targetSeconds={60} maxSeconds={80} />
      </section>

      {/* Open Ruled 5-Stage Lineage Index (No Boxed Cards) */}
      <div className="section-overline">Rule Lineage Index</div>
      <section className="pipeline-index" aria-label="Rule lineage pipeline counts">
        {pipelineNodes.map((n, idx) => (
          <div key={n.label} className="pipeline-cell">
            <div className="pipeline-cell-top">
              <span className="pipeline-cell-idx">{String(idx + 1).padStart(2, "0")}</span>
              <span
                className={`pipeline-dot${n.value > 0 ? (n.overlay ? " overlay" : " nonzero") : ""}`}
                aria-hidden="true"
              />
            </div>
            <div className="pipeline-num">{loading ? "—" : n.value}</div>
            <div className="pipeline-lbl">{n.label}</div>
          </div>
        ))}
      </section>

      {/* Balanced Operational Split */}
      <div className="grid-2">
        <section className="sheet">
          <div className="sheet-header">
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <h3>Official CMS Baseline</h3>
              <span className="badge badge-stone">Read-Only</span>
            </div>
            <button type="button" className="btn" onClick={() => onNavigate("cms")}>
              Inspect Tables
            </button>
          </div>
          {cmsActive ? (
            <div className="kv-rows">
              <div className="kv-row">
                <span className="kv-big">{cmsActive.total_ptp_rows.toLocaleString()}</span>
                <span className="muted">Procedure-to-Procedure (PTP) edit rows</span>
              </div>
              <div className="kv-row">
                <span className="kv-big">{cmsActive.total_mue_rows.toLocaleString()}</span>
                <span className="muted">Medically Unlikely Edits (MUE) rows</span>
              </div>
              <div className="kv-row">
                <span className="mono" style={{ fontWeight: 600 }}>{cmsActive.loaded_quarters.join(", ")}</span>
                <span className="muted">Active CMS Release Quarters</span>
              </div>
              <div className="kv-row">
                <CopyableMono value={cmsActive.snapshot_id} label="Copy CMS snapshot ID" />
                <span className="muted">Immutable Snapshot ID</span>
              </div>
            </div>
          ) : (
            <div className="empty-state">
              {loading
                ? "Loading CMS baseline…"
                : cmsUnavailable
                ? "CMS baseline Parquet files are not loaded in this cloud demo. Run locally with licensed datasets to inspect live tables."
                : "CMS metadata unavailable."}
            </div>
          )}
        </section>

        <section className="sheet">
          <div className="sheet-header">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <h3>Active Custom Overlay</h3>
              {activeOverlay && <StatusBadge value={activeOverlay.event_type} />}
            </div>
            <button type="button" className="btn" onClick={() => onNavigate("published")}>
              Release Management
            </button>
          </div>
          {activeOverlay ? (
            <>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 6 }}>
                <span className="mono" style={{ fontSize: 13.5, fontWeight: 700, color: "var(--ink-primary)" }}>
                  {activeOverlay.snapshot_id}
                </span>
                <span className="badge badge-stone">v{activeOverlay.version}</span>
                <span className="muted">{activeOverlay.rule_count} {activeOverlay.rule_count === 1 ? "rule" : "rules"}</span>
              </div>
              <div className="muted" style={{ fontSize: 11, marginBottom: 14 }}>
                <CopyableMono
                  value={activeOverlay.content_sha256}
                  display={`sha256: ${activeOverlay.content_sha256.slice(0, 24)}…${activeOverlay.content_sha256.slice(-8)}`}
                  label="Copy overlay content SHA-256"
                />
              </div>
              {activeOverlay.rule_count === 0 ? (
                <div className="empty-state" style={{ padding: "18px 14px" }}>
                  No custom rules staged in the active overlay.
                  <div style={{ marginTop: 10 }}>
                    <button type="button" className="btn btn-primary" onClick={() => onNavigate("editor")}>
                      Author First Custom Rule
                    </button>
                  </div>
                </div>
              ) : (
                <div className="muted">
                  Published by <strong>{activeOverlay.published_by}</strong> · Immutable overlay snapshot isolated from CMS tables.
                </div>
              )}
            </>
          ) : (
            <div className="empty-state">{loading ? "Loading overlay…" : "Overlay snapshot unavailable."}</div>
          )}
        </section>
      </div>

      {/* Activity Split (only compact tables with clear empty CTAs) */}
      <div className="grid-2">
        <section className="sheet">
          <div className="sheet-header">
            <h3>Recent Custom Rules</h3>
            <button type="button" className="btn btn-ghost" onClick={() => onNavigate("library")}>
              View Rule Library →
            </button>
          </div>
          {rules.length === 0 ? (
            <div className="empty-state">
              <strong>{loading ? "Loading…" : "No custom rules authored yet"}</strong>
              Draft rules in Rule Studio to track validation, simulation, and release lineage here.
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Rule ID</th>
                    <th>Type</th>
                    <th>Quarter</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {rules.slice(0, 5).map((r) => (
                    <tr
                      key={r.version_id}
                      className="clickable"
                      onClick={() => {
                        onSelectRule(r.rule_key);
                        onNavigate("validation");
                      }}
                    >
                      <td className="mono">{r.rule_key}</td>
                      <td>{r.rule_type}</td>
                      <td className="mono">{r.quarter}</td>
                      <td><StatusBadge value={r.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="sheet">
          <div className="sheet-header">
            <h3>Release History</h3>
            <button type="button" className="btn btn-ghost" onClick={() => onNavigate("published")}>
              Manage Releases →
            </button>
          </div>
          {publications.length === 0 ? (
            <div className="empty-state">{loading ? "Loading…" : "No release events recorded."}</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Snapshot ID</th>
                    <th>Ver</th>
                    <th>Event</th>
                    <th className="num">Rules</th>
                  </tr>
                </thead>
                <tbody>
                  {[...publications].reverse().slice(0, 5).map((p) => (
                    <tr key={p.snapshot_id}>
                      <td className="mono">{p.snapshot_id}</td>
                      <td className="mono">v{p.version}</td>
                      <td><StatusBadge value={p.event_type} /></td>
                      <td className="mono num">{p.rule_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

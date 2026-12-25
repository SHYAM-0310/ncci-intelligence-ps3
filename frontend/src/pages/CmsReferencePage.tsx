import { useCallback, useEffect, useState } from "react";
import { SkeletonKpiGrid } from "../components/Skeleton";
import { StatusBadge } from "../components/StatusBadge";
import { apiClient, ApiError } from "../services/apiClient";
import type { ActiveRuleBundleResponse, RuleVersionsResponse } from "../types/api";

export function CmsReferencePage() {
  const [versions, setVersions] = useState<RuleVersionsResponse | null>(null);
  const [active, setActive] = useState<ActiveRuleBundleResponse | null>(null);
  const [quarterFilter, setQuarterFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [cmsUnavailable, setCmsUnavailable] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setCmsUnavailable(false);
    try {
      const [vRes, aRes] = await Promise.all([
        apiClient.getCmsVersions(),
        apiClient.getCmsActive(),
      ]);
      setVersions(vRes);
      setActive(aRes);
    } catch (err) {
      if (err instanceof ApiError && err.status === 503) {
        setCmsUnavailable(true);
      } else {
        setError(err instanceof ApiError ? err.detail : "Failed to load CMS rule metadata.");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const matchRow = (quarter: string, category: string) =>
    (!quarterFilter || quarter === quarterFilter) &&
    (!categoryFilter || category === categoryFilter);

  const ptpFiltered = versions?.ptp_tables.filter((t) => matchRow(t.quarter, t.category)) ?? [];
  const mueFiltered = versions?.mue_tables.filter((t) => matchRow(t.quarter, t.category)) ?? [];
  const maxPtpRows = Math.max(1, ...ptpFiltered.map((t) => t.row_count));
  const maxMueRows = Math.max(1, ...mueFiltered.map((t) => t.row_count));

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-eyebrow">Official Data</div>
          <h2>CMS Reference</h2>
          <p>Read-only official CMS NCCI PTP and MUE tables loaded in memory. These baseline tables cannot be edited or deleted.</p>
        </div>
        <button type="button" className="btn" onClick={() => void load()} disabled={loading}>
          Refresh
        </button>
      </div>

      {cmsUnavailable && (
        <div className="alert alert-warning">
          <strong>Demo · No CMS Data:</strong> Official CMS NCCI PTP and MUE Parquet files
          (9.02M PTP + 67.1K MUE rows) are excluded from this cloud deployment due to AMA CPT®
          licensing and Free-tier memory limits. Run the backend locally with the licensed datasets
          to inspect live table versions and checksums.
        </div>
      )}
      {error && <div className="alert alert-error">{error}</div>}

      {loading && !active ? (
        <SkeletonKpiGrid count={3} />
      ) : (
        active && (
          <div className="grid-3-editorial">
            <div className="editorial-kpi-cell">
              <div className="metric-label">Total PTP Source Rows</div>
              <div className="metric-value forest">{active.total_ptp_rows.toLocaleString()}</div>
              <div className="metric-sub">Practitioner &amp; Hospital · 4 full tables</div>
            </div>
            <div className="editorial-kpi-cell">
              <div className="metric-label">Total MUE Source Rows</div>
              <div className="metric-value forest">{active.total_mue_rows.toLocaleString()}</div>
              <div className="metric-sub">Practitioner, Hospital &amp; DME · 6 full tables</div>
            </div>
            <div className="editorial-kpi-cell">
              <div className="metric-label">Loaded Release Quarters</div>
              <div className="metric-value">{active.loaded_quarters.length}</div>
              <div className="metric-sub mono">
                {active.loaded_quarters.join(", ")} · {active.snapshot_id}
              </div>
            </div>
          </div>
        )
      )}

      {versions && (
        <>
          <section className="sheet-open" style={{ padding: "14px 0" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
              <span className="section-overline" style={{ margin: 0 }}>Filter Tables</span>
              <select
                aria-label="Filter by quarter"
                value={quarterFilter}
                onChange={(e) => setQuarterFilter(e.target.value)}
                style={{ minWidth: 150 }}
              >
                <option value="">All quarters</option>
                {(active?.loaded_quarters ?? []).map((q) => (
                  <option key={q} value={q}>{q}</option>
                ))}
              </select>
              <select
                aria-label="Filter by category"
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
                style={{ minWidth: 150 }}
              >
                <option value="">All categories</option>
                <option value="practitioner">practitioner</option>
                <option value="hospital">hospital</option>
                <option value="dme">dme</option>
              </select>
              {(quarterFilter || categoryFilter) && (
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => {
                    setQuarterFilter("");
                    setCategoryFilter("");
                  }}
                >
                  Clear Filters
                </button>
              )}
              <span className="badge badge-stone" style={{ marginLeft: "auto" }}>Authoritative Read-Only</span>
            </div>
          </section>

          <section className="sheet">
            <div className="sheet-header">
              <div>
                <h3>Official CMS PTP Tables</h3>
                <div className="muted">Procedure-to-Procedure quarterly edit tables</div>
              </div>
              <span className="badge badge-stone mono">{ptpFiltered.length} of {versions.ptp_tables.length} tables</span>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Quarter</th>
                    <th>Category</th>
                    <th>Version</th>
                    <th className="num">Total Rows</th>
                    <th className="num">Active</th>
                    <th className="num">Deleted</th>
                    <th className="num">Exact Dups</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {ptpFiltered.map((t) => (
                    <tr key={`${t.quarter}-${t.category}`}>
                      <td className="mono">{t.quarter}</td>
                      <td>{t.category}</td>
                      <td className="mono">{t.version ?? "—"}</td>
                      <td className="mono num">
                        <div className="coverage-bar-wrap num-wrap">
                          <div className="coverage-track" aria-hidden="true">
                            <div className="coverage-fill" style={{ width: `${Math.round((t.row_count / maxPtpRows) * 100)}%` }} />
                          </div>
                          <span>{t.row_count.toLocaleString()}</span>
                        </div>
                      </td>
                      <td className="mono num">{t.active_row_count.toLocaleString()}</td>
                      <td className="mono num">{t.deleted_row_count.toLocaleString()}</td>
                      <td className="mono num">{t.duplicate_exact_row_count}</td>
                      <td><StatusBadge value={t.completeness_status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="sheet">
            <div className="sheet-header">
              <div>
                <h3>Official CMS MUE Tables</h3>
                <div className="muted">Medically Unlikely Edits quarterly tables</div>
              </div>
              <span className="badge badge-stone mono">{mueFiltered.length} of {versions.mue_tables.length} tables</span>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Quarter</th>
                    <th>Category</th>
                    <th className="num">Total Rows</th>
                    <th>Source File</th>
                    <th>SHA-256</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {mueFiltered.map((t) => (
                    <tr key={`${t.quarter}-${t.category}`}>
                      <td className="mono">{t.quarter}</td>
                      <td>{t.category}</td>
                      <td className="mono num">
                        <div className="coverage-bar-wrap num-wrap">
                          <div className="coverage-track" aria-hidden="true">
                            <div className="coverage-fill sage" style={{ width: `${Math.round((t.row_count / maxMueRows) * 100)}%` }} />
                          </div>
                          <span>{t.row_count.toLocaleString()}</span>
                        </div>
                      </td>
                      <td className="mono">{t.table_file}</td>
                      <td className="mono" title={t.parquet_sha256}>{t.parquet_sha256.slice(0, 16)}…</td>
                      <td><StatusBadge value={t.completeness_status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {versions.unavailable_historical_eras.length > 0 && (
            <div className="alert alert-warning">
              <strong>Historical Coverage Limitations:</strong> {versions.unavailable_historical_eras.join("; ")}
            </div>
          )}
        </>
      )}

      {!versions && !loading && !error && (
        <div className="empty-state">No CMS metadata available.</div>
      )}
    </div>
  );
}

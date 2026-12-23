import { useCallback, useEffect, useState } from "react";
import { ConfirmModal } from "../components/ConfirmModal";
import { CopyableMono } from "../components/CopyableMono";
import { SkeletonKpiGrid } from "../components/Skeleton";
import { StatusBadge } from "../components/StatusBadge";
import { apiClient, ApiError } from "../services/apiClient";
import type { OverlaySnapshot } from "../types/api";

interface PublishedRulesPageProps {
  onOverlayChanged: () => void;
  onNotify: (kind: "success" | "error" | "info", message: string) => void;
}

export function PublishedRulesPage({ onOverlayChanged, onNotify }: PublishedRulesPageProps) {
  const [active, setActive] = useState<OverlaySnapshot | null>(null);
  const [history, setHistory] = useState<OverlaySnapshot[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [rollbackTarget, setRollbackTarget] = useState<OverlaySnapshot | null>(null);
  const [actor, setActor] = useState("publisher_1");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [act, list] = await Promise.all([
        apiClient.getActivePublication(),
        apiClient.listPublications(),
      ]);
      setActive(act);
      setHistory(list.publications);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load publications.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleRollback = async () => {
    if (!rollbackTarget) return;
    if (!reason.trim()) {
      setError("A rollback reason is required.");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const restored = await apiClient.rollbackPublication(rollbackTarget.snapshot_id, {
        actor: actor.trim() || "publisher_1",
        reason: reason.trim(),
        confirmed: true,
      });
      setRollbackTarget(null);
      setReason("");
      setNotice(
        `Rolled back to ${rollbackTarget.snapshot_id}. Created new immutable snapshot ${restored.snapshot_id} (v${restored.version}); all prior history preserved.`
      );
      onNotify("success", `Rolled back to v${rollbackTarget.version} (new v${restored.version})`);
      onOverlayChanged();
      await load();
    } catch (err) {
      setRollbackTarget(null);
      setError(err instanceof ApiError ? err.detail : "Rollback failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-eyebrow">07 · Chronological Audit &amp; Snapshot Registry</div>
          <h2>Release Management</h2>
          <p>Active immutable custom-rule overlay snapshot and append-only publication &amp; rollback lineage.</p>
        </div>
        <button type="button" className="btn" onClick={() => void load()} disabled={loading}>
          Refresh
        </button>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-success">{notice}</div>}

      <div className="alert alert-info">
        Rollback creates a <strong>new immutable release event</strong> referencing the restored snapshot. Previous snapshots and audit history are never deleted.
      </div>

      {loading && !active ? (
        <SkeletonKpiGrid count={3} />
      ) : (
        <section className="sheet">
          <div className="sheet-header">
            <div>
              <h3>Active Custom Overlay Snapshot</h3>
              <div className="muted">Isolated from live <span className="mono">/api/v1/claims/process</span> and official CMS baseline</div>
            </div>
            {active && <StatusBadge value={active.event_type} />}
          </div>
          {active ? (
            <>
              <div className="kv-grid">
                <div>
                  <div className="kv-label">Snapshot ID</div>
                  <div className="kv-value">
                    <CopyableMono value={active.snapshot_id} label="Copy active snapshot ID" />
                  </div>
                </div>
                <div>
                  <div className="kv-label">Overlay Version</div>
                  <div className="kv-value mono">v{active.version}</div>
                </div>
                <div>
                  <div className="kv-label">Rules Count</div>
                  <div className="kv-value mono">{active.rule_count}</div>
                </div>
                <div>
                  <div className="kv-label">Published By</div>
                  <div className="kv-value">{active.published_by}</div>
                </div>
                <div>
                  <div className="kv-label">Parent Snapshot</div>
                  <div className="kv-value mono">{active.parent_snapshot_id ?? "—"}</div>
                </div>
                <div>
                  <div className="kv-label">Provenance</div>
                  <div className="kv-value mono">{active.provenance}</div>
                </div>
                <div style={{ gridColumn: "1 / -1", borderTop: "1px solid var(--border-hairline)", paddingTop: 12 }}>
                  <div className="kv-label">Content SHA-256</div>
                  <div className="kv-value">
                    <CopyableMono value={active.content_sha256} label="Copy content SHA-256" />
                  </div>
                </div>
              </div>
              {active.rule_count === 0 && (
                <div className="empty-state" style={{ marginTop: 16, padding: "16px 14px" }}>
                  <strong>Overlay is currently empty (0 staged rules)</strong>
                  Approve and publish a rule version from Impact Analysis to populate a new immutable overlay snapshot.
                </div>
              )}
            </>
          ) : (
            <div className="empty-state">Active overlay unavailable.</div>
          )}
        </section>
      )}

      {history.length > 0 && (
        <section className="sheet">
          <div className="sheet-header">
            <div>
              <h3>Chronological Audit Timeline</h3>
              <div className="muted">Newest snapshot first · Immutable forest-spine lineage</div>
            </div>
            <span className="badge badge-stone mono">{history.length} {history.length === 1 ? "event" : "events"}</span>
          </div>
          <div className="timeline">
            {[...history].reverse().slice(0, 8).map((s) => {
              const isCurrent = active?.snapshot_id === s.snapshot_id;
              const isRollback = s.event_type === "ROLLED_BACK";
              return (
                <div
                  key={`tl-${s.snapshot_id}`}
                  className={`timeline-item${isCurrent ? " active" : ""}${isRollback ? " rollback" : ""}`}
                >
                  <span className="timeline-dot" aria-hidden="true" />
                  <div className="timeline-head">
                    <span className="mono" style={{ fontWeight: 600, color: "var(--ink)" }}>v{s.version}</span>
                    <span className="mono" style={{ fontSize: 12 }}>{s.snapshot_id}</span>
                    <StatusBadge value={s.event_type} />
                    {isCurrent && <span className="badge badge-forest">ACTIVE</span>}
                  </div>
                  <div className="timeline-meta">
                    {s.rule_count} {s.rule_count === 1 ? "rule" : "rules"} · Actor: <strong>{s.published_by}</strong> ·{" "}
                    <span className="mono">{s.published_at_utc.slice(0, 19)}Z</span>
                    {s.restored_from_snapshot_id && (
                      <> · Restored from <span className="mono">{s.restored_from_snapshot_id}</span></>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      <section className="sheet">
        <div className="sheet-header">
          <div>
            <h3>Publication &amp; Rollback Registry</h3>
            <div className="muted">Complete immutable audit trail</div>
          </div>
          <span className="badge badge-stone mono">
            {history.length} {history.length === 1 ? "event" : "events"}
          </span>
        </div>
        {history.length === 0 ? (
          <div className="empty-state">{loading ? "Loading…" : "No release snapshots recorded."}</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Ver</th>
                  <th>Snapshot ID</th>
                  <th>Event</th>
                  <th className="num">Rules</th>
                  <th>Parent</th>
                  <th>Restored From</th>
                  <th>Actor</th>
                  <th>Timestamp (UTC)</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {[...history].reverse().map((s) => {
                  const isCurrent = active?.snapshot_id === s.snapshot_id;
                  return (
                    <tr key={s.snapshot_id} className={isCurrent ? "selected" : undefined}>
                      <td className="mono">v{s.version}</td>
                      <td className="mono">{s.snapshot_id}</td>
                      <td><StatusBadge value={s.event_type} /></td>
                      <td className="mono num">{s.rule_count}</td>
                      <td className="mono">{s.parent_snapshot_id ?? "—"}</td>
                      <td className="mono">{s.restored_from_snapshot_id ?? "—"}</td>
                      <td>{s.published_by}</td>
                      <td className="mono">{s.published_at_utc.slice(0, 19)}Z</td>
                      <td>
                        {isCurrent ? (
                          <span className="badge badge-forest">ACTIVE</span>
                        ) : (
                          <button type="button" className="btn" onClick={() => setRollbackTarget(s)}>
                            Rollback Here
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <ConfirmModal
        open={rollbackTarget !== null}
        title="Confirm Overlay Rollback"
        description={
          rollbackTarget
            ? `Roll back active overlay to snapshot ${rollbackTarget.snapshot_id} (v${rollbackTarget.version}, ${rollbackTarget.rule_count} rule(s))? This creates a NEW immutable ROLLED_BACK snapshot and preserves all previous publication history.`
            : ""
        }
        confirmLabel="Confirm Rollback"
        confirmVariant="danger"
        actorLabel="Actor Name"
        actorValue={actor}
        onActorChange={setActor}
        noteLabel="Rollback Reason (required)"
        noteValue={reason}
        onNoteChange={setReason}
        busy={busy}
        onCancel={() => setRollbackTarget(null)}
        onConfirm={() => void handleRollback()}
      />
    </div>
  );
}

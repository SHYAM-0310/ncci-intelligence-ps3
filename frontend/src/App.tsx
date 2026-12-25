import { useCallback, useEffect, useRef, useState } from "react";
import { Layout, type ApiMode, type NavPage } from "./components/Layout";
import { ToastStack, type ToastItem } from "./components/Toast";
import { ClaimAdjudicationPage } from "./pages/ClaimAdjudicationPage";
import { CmsReferencePage } from "./pages/CmsReferencePage";
import { DashboardPage } from "./pages/DashboardPage";
import { PublishedRulesPage } from "./pages/PublishedRulesPage";
import { RuleEditorPage } from "./pages/RuleEditorPage";
import { RuleLibraryPage } from "./pages/RuleLibraryPage";
import { SimulationPage } from "./pages/SimulationPage";
import { ValidationPage } from "./pages/ValidationPage";
import { apiClient, ApiError } from "./services/apiClient";
import type { HealthResponse, OverlaySnapshot } from "./types/api";

export default function App() {
  const [page, setPage] = useState<NavPage>("dashboard");
  const [selectedRuleId, setSelectedRuleId] = useState<string | null>(null);
  const [apiMode, setApiMode] = useState<ApiMode>("checking");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [activeOverlay, setActiveOverlay] = useState<OverlaySnapshot | null>(null);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const toastSeq = useRef(0);

  const pushToast = useCallback((kind: ToastItem["kind"], message: string) => {
    const id = ++toastSeq.current;
    setToasts((prev) => [...prev.slice(-3), { id, kind, message }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4500);
  }, []);

  const dismissToast = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const refreshStatus = useCallback(async () => {
    const [hRes, ovRes] = await Promise.allSettled([
      apiClient.getHealthStatus(),
      apiClient.getActivePublication(),
    ]);

    const overlay = ovRes.status === "fulfilled" ? ovRes.value : null;
    if (overlay) {
      setActiveOverlay(overlay);
    }

    if (hRes.status === "fulfilled") {
      const { health: h } = hRes.value;
      setHealth(h);
      if (h.status === "ok" && h.active_bundle_available) {
        setApiMode("online");
        setHealthError(null);
      } else {
        setApiMode("demo_no_cms");
        setHealthError(null);
      }
      return;
    }

    // If /health failed transiently (e.g. cold-start) but custom-rule API responded 200,
    // backend is reachable in cloud demo mode without CMS data.
    if (overlay) {
      setHealth(null);
      setApiMode("demo_no_cms");
      setHealthError(null);
      return;
    }

    setHealth(null);
    setActiveOverlay(null);
    setApiMode("offline");
    setHealthError(hRes.reason instanceof ApiError ? hRes.reason.detail : "Backend unreachable.");
  }, []);

  useEffect(() => {
    void refreshStatus();
  }, [refreshStatus]);

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [page]);

  return (
    <Layout
      activePage={page}
      onNavigate={setPage}
      apiMode={apiMode}
      health={health}
      healthError={healthError}
      activeOverlay={activeOverlay}
    >
      {apiMode === "offline" && healthError && (
        <div className="alert alert-error">
          <strong>Backend Connection Issue:</strong> {healthError}
        </div>
      )}

      {apiMode === "demo_no_cms" && (
        <div className="alert alert-warning">
          <strong>Demo · No CMS Data:</strong> Backend API is live for custom-rule workflows
          (Rule Studio, Rule Library, Release Management). Official CMS PTP/MUE Parquet tables
          are excluded from this cloud demo (AMA CPT® licensing &amp; Free-tier RAM limit) —
          run locally with licensed datasets for full claim adjudication.
        </div>
      )}

      {page === "dashboard" && (
        <DashboardPage onNavigate={setPage} onSelectRule={setSelectedRuleId} />
      )}
      {page === "adjudicate" && (
        <ClaimAdjudicationPage
          apiMode={apiMode}
          activeOverlay={activeOverlay}
          onNotify={pushToast}
          onNavigate={setPage}
        />
      )}
      {page === "editor" && (
        <RuleEditorPage
          onRuleCreated={(id) => {
            setSelectedRuleId(id);
            pushToast("success", `Saved draft ${id}`);
          }}
          onNotify={pushToast}
          onNavigate={setPage}
        />
      )}
      {page === "library" && (
        <RuleLibraryPage
          selectedRuleId={selectedRuleId}
          onSelectRule={setSelectedRuleId}
          onNavigate={setPage}
        />
      )}
      {page === "validation" && (
        <ValidationPage
          selectedRuleId={selectedRuleId}
          onSelectRule={setSelectedRuleId}
          onNavigate={setPage}
          onNotify={pushToast}
        />
      )}
      {page === "simulation" && (
        <SimulationPage
          selectedRuleId={selectedRuleId}
          onSelectRule={setSelectedRuleId}
          onNavigate={setPage}
          onOverlayChanged={() => void refreshStatus()}
          onNotify={pushToast}
        />
      )}
      {page === "published" && (
        <PublishedRulesPage
          onOverlayChanged={() => void refreshStatus()}
          onNotify={pushToast}
        />
      )}
      {page === "cms" && <CmsReferencePage />}

      <ToastStack items={toasts} onDismiss={dismissToast} />
    </Layout>
  );
}

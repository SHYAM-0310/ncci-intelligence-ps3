import { useCallback, useEffect, useRef, useState } from "react";
import { Layout, type NavPage } from "./components/Layout";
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
    try {
      const [h, ov] = await Promise.all([
        apiClient.getHealth(),
        apiClient.getActivePublication(),
      ]);
      setHealth(h);
      setActiveOverlay(ov);
      setHealthError(null);
    } catch (err) {
      setHealth(null);
      setHealthError(err instanceof ApiError ? err.detail : "Backend unreachable.");
    }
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
      health={health}
      healthError={healthError}
      activeOverlay={activeOverlay}
    >
      {healthError && (
        <div className="alert alert-error">
          <strong>Backend Connection Issue:</strong> {healthError}
        </div>
      )}

      {page === "dashboard" && (
        <DashboardPage onNavigate={setPage} onSelectRule={setSelectedRuleId} />
      )}
      {page === "adjudicate" && (
        <ClaimAdjudicationPage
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

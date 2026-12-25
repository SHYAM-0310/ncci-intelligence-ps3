import { useState, type ReactNode } from "react";
import { API_BASE_URL } from "../services/apiClient";
import type { HealthResponse, OverlaySnapshot } from "../types/api";
import { BrandMark } from "./BrandMark";
import {
  IconAdjudicate,
  IconCollapse,
  IconDashboard,
  IconDatabase,
  IconEditor,
  IconLibrary,
  IconPublished,
  IconSimulate,
  IconValidate,
} from "./Icons";

export type NavPage =
  | "dashboard"
  | "adjudicate"
  | "editor"
  | "library"
  | "validation"
  | "simulation"
  | "published"
  | "cms";

type NavGroup = "OPERATIONS" | "CUSTOM" | "DATA";

const NAV_ITEMS: Array<{
  id: NavPage;
  step?: string;
  label: string;
  hint: string;
  group: NavGroup;
  icon: ReactNode;
}> = [
  { id: "dashboard", label: "Overview", hint: "System health, benchmark & summary", group: "OPERATIONS", icon: <IconDashboard /> },
  { id: "adjudicate", label: "Live Adjudication", hint: "Check a single claim", group: "OPERATIONS", icon: <IconAdjudicate /> },
  { id: "editor", step: "1", label: "Rule Studio", hint: "Write a custom rule draft", group: "CUSTOM", icon: <IconEditor /> },
  { id: "validation", step: "2", label: "Validation Center", hint: "Check conflicts vs CMS", group: "CUSTOM", icon: <IconValidate /> },
  { id: "simulation", step: "3", label: "Impact Analysis", hint: "Simulate, approve & publish", group: "CUSTOM", icon: <IconSimulate /> },
  { id: "library", label: "Rule Library", hint: "Your custom rules & versions", group: "CUSTOM", icon: <IconLibrary /> },
  { id: "published", label: "Release Management", hint: "Published snapshots & rollback", group: "CUSTOM", icon: <IconPublished /> },
  { id: "cms", label: "CMS Reference", hint: "Read-only official CMS tables", group: "DATA", icon: <IconDatabase /> },
];

const PAGE_LABELS: Record<NavPage, { section: string; title: string }> = {
  dashboard: { section: "Operations", title: "Overview" },
  adjudicate: { section: "Operations", title: "Live Adjudication" },
  editor: { section: "Custom Rules", title: "Rule Studio" },
  validation: { section: "Custom Rules", title: "Validation Center" },
  simulation: { section: "Custom Rules", title: "Impact Analysis" },
  library: { section: "Custom Rules", title: "Rule Library" },
  published: { section: "Custom Rules", title: "Release Management" },
  cms: { section: "Official Data", title: "CMS Reference" },
};

export type ApiMode = "checking" | "online" | "demo_no_cms" | "offline";

interface LayoutProps {
  activePage: NavPage;
  onNavigate: (page: NavPage) => void;
  apiMode: ApiMode;
  health: HealthResponse | null;
  healthError: string | null;
  activeOverlay: OverlaySnapshot | null;
  children: ReactNode;
}

export function Layout({
  activePage,
  onNavigate,
  apiMode,
  health,
  healthError,
  activeOverlay,
  children,
}: LayoutProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const pillClass =
    apiMode === "online"
      ? "status-pill-ok"
      : apiMode === "demo_no_cms"
      ? "status-pill-warn"
      : apiMode === "checking"
      ? ""
      : "status-pill-err";
  const dotClass =
    apiMode === "online"
      ? "ok"
      : apiMode === "demo_no_cms"
      ? "warn"
      : apiMode === "checking"
      ? ""
      : "err";
  const statusLabel =
    apiMode === "online"
      ? "API Online"
      : apiMode === "demo_no_cms"
      ? "Demo · No CMS Data"
      : apiMode === "checking"
      ? "Connecting…"
      : "API Offline";
  const statusTitle =
    apiMode === "demo_no_cms"
      ? "Backend API is online for custom-rule workflows; official CMS PTP/MUE Parquet tables are not loaded in this cloud demo."
      : healthError ?? "FastAPI rules engine status";

  const handleNav = (id: NavPage) => {
    onNavigate(id);
    setMobileOpen(false);
  };

  const renderGroup = (group: NavGroup, heading: string) => (
    <div className="nav-group">
      {!collapsed && <div className="nav-group-label">{heading}</div>}
      <ul className="nav-list">
        {NAV_ITEMS.filter((it) => it.group === group).map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className={`nav-btn${activePage === item.id ? " active" : ""}`}
              onClick={() => handleNav(item.id)}
              title={collapsed ? `${item.label} — ${item.hint}` : item.hint}
              aria-current={activePage === item.id ? "page" : undefined}
            >
              {item.icon}
              {!collapsed && <span className="nav-text">{item.label}</span>}
              {!collapsed && item.step && (
                <span className="nav-step-pill" aria-hidden="true">{item.step}</span>
              )}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );

  return (
    <div className={`app-shell${collapsed ? " collapsed" : ""}${mobileOpen ? " mobile-nav-open" : ""}`}>
      {mobileOpen && (
        <div
          className="mobile-backdrop"
          onClick={() => setMobileOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside className="sidebar" aria-label="Primary navigation">
        <div className="brand">
          <BrandMark size={30} variant="forest" />
          {!collapsed && (
            <div className="brand-copy">
              <div className="brand-name">NCCI Intelligence</div>
              <div className="brand-tag">Payment Integrity Console</div>
            </div>
          )}
        </div>

        <nav aria-label="Main navigation" className="rail-nav">
          {renderGroup("OPERATIONS", "Operations")}
          {renderGroup("CUSTOM", "Custom Rules")}
          {renderGroup("DATA", "Official Data")}
        </nav>

        <div className="rail-bottom">
          <button
            type="button"
            className="collapse-btn"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            <IconCollapse flipped={collapsed} />
            {!collapsed && <span>Collapse sidebar</span>}
          </button>
          {!collapsed && (
            <div className="rail-meta">
              <div className="rail-meta-row">
                <span className="rail-meta-key">CMS baseline</span>
                <span className="rail-meta-val">Read-only</span>
              </div>
              <div className="rail-meta-row" title={API_BASE_URL || "Local rules engine (same-origin proxy)"}>
                <span className="rail-meta-key">Engine mode</span>
                <span className="rail-meta-val">{API_BASE_URL ? "Remote" : "Local"}</span>
              </div>
            </div>
          )}
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="mobile-menu-btn"
              onClick={() => setMobileOpen((o) => !o)}
              aria-label="Toggle navigation menu"
              aria-expanded={mobileOpen}
            >
              <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round">
                <path d="M3 5.5H17M3 10H17M3 14.5H17" />
              </svg>
            </button>
            <div className="breadcrumb" aria-label="Breadcrumb">
              <span className="breadcrumb-root">{PAGE_LABELS[activePage].section}</span>
              <span className="breadcrumb-sep" aria-hidden="true">/</span>
              <span className="breadcrumb-cur">{PAGE_LABELS[activePage].title}</span>
            </div>
          </div>

          <div className="topbar-telemetry">
            <span
              className={`telemetry-item ${pillClass}`}
              title={statusTitle}
            >
              {dotClass && <span className={`status-dot ${dotClass}`} />}
              {statusLabel}
            </span>
            <span
              className="telemetry-item telemetry-hide-sm"
              title={
                apiMode === "demo_no_cms"
                  ? "CMS PTP/MUE Parquet files are excluded from the cloud demo due to AMA CPT licensing and Free-tier RAM limits."
                  : "Active read-only CMS rule snapshot loaded in memory"
              }
            >
              <span className="telemetry-lbl">CMS</span>
              <span className="mono">
                {health?.active_snapshot_id ?? (apiMode === "demo_no_cms" ? "Not Loaded" : apiMode === "checking" ? "…" : "Unavailable")}
              </span>
            </span>
            <span
              className="telemetry-item"
              title={
                activeOverlay
                  ? `Custom rules overlay version v${activeOverlay.version} (${activeOverlay.rule_count} rules)`
                  : "Custom rules overlay version"
              }
            >
              <span className="telemetry-lbl">Overlay</span>
              <span className="mono">
                {activeOverlay ? `v${activeOverlay.version} (${activeOverlay.rule_count})` : "—"}
              </span>
            </span>
          </div>
        </header>

        <main className="content">
          <div key={activePage} className="page-view">
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}

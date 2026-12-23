import { useState, type ReactNode } from "react";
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

const NAV_ITEMS: Array<{
  id: NavPage;
  index: string;
  label: string;
  group: "CORE" | "GOVERNANCE";
  icon: ReactNode;
}> = [
  { id: "dashboard", index: "01", label: "Intelligence Overview", group: "CORE", icon: <IconDashboard /> },
  { id: "adjudicate", index: "02", label: "Live Adjudication", group: "CORE", icon: <IconAdjudicate /> },
  { id: "editor", index: "03", label: "Rule Studio", group: "CORE", icon: <IconEditor /> },
  { id: "simulation", index: "04", label: "Impact Analysis", group: "CORE", icon: <IconSimulate /> },
  { id: "library", index: "05", label: "Rule Library", group: "GOVERNANCE", icon: <IconLibrary /> },
  { id: "validation", index: "06", label: "Validation Center", group: "GOVERNANCE", icon: <IconValidate /> },
  { id: "published", index: "07", label: "Release Management", group: "GOVERNANCE", icon: <IconPublished /> },
  { id: "cms", index: "08", label: "CMS Reference", group: "GOVERNANCE", icon: <IconDatabase /> },
];

const PAGE_LABELS: Record<NavPage, { section: string; title: string }> = {
  dashboard: { section: "Briefing", title: "Intelligence Overview" },
  adjudicate: { section: "Workspace", title: "Live Adjudication" },
  editor: { section: "Authoring", title: "Rule Studio" },
  simulation: { section: "Analysis", title: "Impact Analysis" },
  library: { section: "Catalog", title: "Rule Library" },
  validation: { section: "Verification", title: "Validation Center" },
  published: { section: "Registry", title: "Release Management" },
  cms: { section: "Provenance", title: "CMS Reference" },
};

interface LayoutProps {
  activePage: NavPage;
  onNavigate: (page: NavPage) => void;
  health: HealthResponse | null;
  healthError: string | null;
  activeOverlay: OverlaySnapshot | null;
  children: ReactNode;
}

export function Layout({
  activePage,
  onNavigate,
  health,
  healthError,
  activeOverlay,
  children,
}: LayoutProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const apiOk = health?.status === "ok" && health.active_bundle_available;

  const handleNav = (id: NavPage) => {
    onNavigate(id);
    setMobileOpen(false);
  };

  const renderGroup = (group: "CORE" | "GOVERNANCE", heading: string) => (
    <div className="nav-group">
      {!collapsed && <div className="nav-group-label">{heading}</div>}
      <ul className="nav-list">
        {NAV_ITEMS.filter((it) => it.group === group).map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className={`nav-btn${activePage === item.id ? " active" : ""}`}
              onClick={() => handleNav(item.id)}
              title={collapsed ? item.label : undefined}
              aria-current={activePage === item.id ? "page" : undefined}
            >
              {!collapsed && <span className="nav-idx">{item.index}</span>}
              {item.icon}
              {!collapsed && <span className="nav-text">{item.label}</span>}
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

      <aside className="sidebar" aria-label="Primary navigation rail">
        <div className="brand">
          <BrandMark size={30} variant="forest" />
          {!collapsed && (
            <div className="brand-copy">
              <div className="brand-name">NCCI INTELLIGENCE</div>
              <div className="brand-tag">Payment Integrity · PS3</div>
            </div>
          )}
        </div>

        <nav aria-label="Main navigation" className="rail-nav">
          {renderGroup("CORE", "01–04  Workspace")}
          {renderGroup("GOVERNANCE", "05–08  Governance")}
        </nav>

        <div className="rail-bottom">
          <button
            type="button"
            className="collapse-btn"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            <IconCollapse flipped={collapsed} />
            {!collapsed && <span>Compact rail</span>}
          </button>
          {!collapsed && (
            <div className="rail-meta">
              <div className="rail-meta-row">
                <span className="rail-meta-key">CMS BASELINE</span>
                <span className="rail-meta-val">Read-Only</span>
              </div>
              <div className="rail-meta-row">
                <span className="rail-meta-key">ENDPOINT</span>
                <span className="rail-meta-val mono">127.0.0.1:8000</span>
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
            <span className="telemetry-item" title={healthError ?? undefined}>
              <span className={`status-dot ${apiOk ? "ok" : "err"}`} />
              API {apiOk ? "Online" : "Offline"}
            </span>
            <span className="telemetry-sep" aria-hidden="true" />
            <span className="telemetry-item telemetry-hide-sm">
              <span className="telemetry-lbl">CMS</span>
              <span className="mono">{health?.active_snapshot_id ?? "Unavailable"}</span>
            </span>
            <span className="telemetry-sep telemetry-hide-sm" aria-hidden="true" />
            <span className="telemetry-item">
              <span className="telemetry-lbl">Overlay</span>
              <span className="mono">{activeOverlay ? `v${activeOverlay.version}` : "—"}</span>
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

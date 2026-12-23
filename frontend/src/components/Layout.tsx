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

const NAV_ITEMS: Array<{ id: NavPage; label: string; group: "CORE" | "GOVERNANCE"; icon: ReactNode }> = [
  { id: "dashboard", label: "Intelligence Overview", group: "CORE", icon: <IconDashboard /> },
  { id: "adjudicate", label: "Live Adjudication", group: "CORE", icon: <IconAdjudicate /> },
  { id: "editor", label: "Rule Studio", group: "CORE", icon: <IconEditor /> },
  { id: "simulation", label: "Impact Analysis", group: "CORE", icon: <IconSimulate /> },
  { id: "library", label: "Rule Library", group: "GOVERNANCE", icon: <IconLibrary /> },
  { id: "validation", label: "Validation Center", group: "GOVERNANCE", icon: <IconValidate /> },
  { id: "published", label: "Release Management", group: "GOVERNANCE", icon: <IconPublished /> },
  { id: "cms", label: "CMS Reference", group: "GOVERNANCE", icon: <IconDatabase /> },
];

const PAGE_LABELS: Record<NavPage, string> = {
  dashboard: "Intelligence Overview",
  adjudicate: "Live Adjudication",
  editor: "Rule Studio",
  simulation: "Impact Analysis",
  library: "Rule Library",
  validation: "Validation Center",
  published: "Release Management",
  cms: "CMS Reference",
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
  const apiOk = health?.status === "ok" && health.active_bundle_available;

  const renderGroup = (group: "CORE" | "GOVERNANCE", heading: string) => (
    <div className="nav-group">
      {!collapsed && <div className="nav-group-label">{heading}</div>}
      <ul className="nav-list">
        {NAV_ITEMS.filter((it) => it.group === group).map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className={`nav-btn${activePage === item.id ? " active" : ""}`}
              onClick={() => onNavigate(item.id)}
              title={collapsed ? item.label : undefined}
              aria-current={activePage === item.id ? "page" : undefined}
            >
              {item.icon}
              {!collapsed && <span>{item.label}</span>}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );

  return (
    <div className={`app-shell${collapsed ? " collapsed" : ""}`}>
      <aside className="sidebar" aria-label="Sidebar">
        <div className="brand">
          <BrandMark size={28} variant="rail" />
          {!collapsed && (
            <div className="brand-copy">
              <div className="brand-name">NCCI INTELLIGENCE</div>
              <div className="brand-tag">EXL × IIT Madras Shaastra 2027</div>
            </div>
          )}
        </div>

        <nav aria-label="Main navigation">
          {renderGroup("CORE", "Workspace")}
          {renderGroup("GOVERNANCE", "Catalog & Governance")}
        </nav>

        <div className="rail-bottom">
          <button
            type="button"
            className="collapse-btn"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            <IconCollapse flipped={collapsed} />
            {!collapsed && <span>Collapse rail</span>}
          </button>
          {!collapsed && (
            <div className="rail-meta">
              <div><strong>CMS Baseline</strong> · Read-Only</div>
              <div><strong>Overlay Store</strong> · 127.0.0.1:8000</div>
            </div>
          )}
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="breadcrumb" aria-label="Breadcrumb">
            <span className="breadcrumb-root">NCCI Intelligence</span>
            <span className="breadcrumb-sep">/</span>
            <span className="breadcrumb-cur">{PAGE_LABELS[activePage]}</span>
          </div>
          <div className="topbar-telemetry">
            <span className="telemetry-item" title={healthError ?? undefined}>
              <span className={`status-dot ${apiOk ? "ok" : "err"}`} />
              API {apiOk ? "Online" : "Offline"}
            </span>
            <span className="telemetry-sep" aria-hidden="true" />
            <span className="telemetry-item">
              <span className="status-dot neutral" />
              CMS <span className="mono">{health?.active_snapshot_id ?? "Unavailable"}</span>
            </span>
            <span className="telemetry-sep" aria-hidden="true" />
            <span className="telemetry-item">
              Overlay <span className="mono">{activeOverlay ? `v${activeOverlay.version}` : "—"}</span>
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

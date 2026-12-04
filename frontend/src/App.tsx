import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  ChevronLeft,
  ChevronRight,
  FileCheck2,
  Gauge,
  LayoutDashboard,
  MessageSquareText,
  RefreshCw,
  Settings,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
} from "lucide-react";
import { api } from "./api/client";
import type { DashboardMetrics } from "./types";
import { ExecutiveDashboard } from "./pages/ExecutiveDashboard";
import { ConversationExplorer } from "./pages/ConversationExplorer";
import { SafetyViolations } from "./pages/SafetyViolations";
import { InvariantMonitoring } from "./pages/InvariantMonitoring";
import { HumanReviewCenter } from "./pages/HumanReviewCenter";
import { PerformanceBenchmarking } from "./pages/PerformanceBenchmarking";
import { AuditReports } from "./pages/AuditReports";
import { SettingsPage } from "./pages/SettingsPage";

type PageKey =
  | "executive"
  | "explorer"
  | "violations"
  | "invariants"
  | "reviews"
  | "performance"
  | "audit"
  | "settings";

const NAV_ITEMS: { key: PageKey; label: string; icon: typeof LayoutDashboard }[] = [
  { key: "executive", label: "Executive Dashboard", icon: LayoutDashboard },
  { key: "explorer", label: "Conversation Explorer", icon: MessageSquareText },
  { key: "violations", label: "Safety Violations", icon: ShieldAlert },
  { key: "invariants", label: "Invariant Monitoring", icon: ShieldCheck },
  { key: "reviews", label: "Human Review Center", icon: UserCheck },
  { key: "performance", label: "Performance & Benchmarking", icon: Gauge },
  { key: "audit", label: "Audit Reports", icon: FileCheck2 },
  { key: "settings", label: "Settings", icon: Settings },
];

export default function App() {
  const [page, setPage] = useState<PageKey>("executive");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [metrics, setMetrics] = useState<DashboardMetrics | null>(null);
  const [backendHealthy, setBackendHealthy] = useState<boolean>(false);
  const [simulating, setSimulating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [reviewerId, setReviewerId] = useState(() => localStorage.getItem("vg_reviewer_id") || "analyst-sarah-01");
  const [reviewerRole, setReviewerRole] = useState(() => localStorage.getItem("vg_reviewer_role") || "SENIOR_REVIEWER");
  const [autoRefreshSec, setAutoRefreshSec] = useState(() => Number(localStorage.getItem("vg_refresh_sec") || "0"));

  const refreshMetrics = useCallback(async () => {
    try {
      const [h, m] = await Promise.all([api.getHealth(), api.getMetrics()]);
      setBackendHealthy(h.status === "healthy");
      setMetrics(m);
      setError(null);
    } catch (err) {
      setBackendHealthy(false);
      setError(err instanceof Error ? err.message : "Backend API unreachable");
    }
  }, []);

  useEffect(() => {
    refreshMetrics();
  }, [refreshMetrics]);

  useEffect(() => {
    if (!autoRefreshSec) return;
    const timer = setInterval(() => {
      refreshMetrics();
    }, autoRefreshSec * 1000);
    return () => clearInterval(timer);
  }, [autoRefreshSec, refreshMetrics]);

  const handleSimulate = async (count: number, violationRate: number) => {
    setSimulating(true);
    try {
      await api.simulateTraffic(count, violationRate);
      await refreshMetrics();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Simulation failed");
    } finally {
      setSimulating(false);
    }
  };

  const handleSavePrefs = (prefs: { reviewerId: string; reviewerRole: string; autoRefreshSec: number }) => {
    setReviewerId(prefs.reviewerId);
    setReviewerRole(prefs.reviewerRole);
    setAutoRefreshSec(prefs.autoRefreshSec);
    localStorage.setItem("vg_reviewer_id", prefs.reviewerId);
    localStorage.setItem("vg_reviewer_role", prefs.reviewerRole);
    localStorage.setItem("vg_refresh_sec", String(prefs.autoRefreshSec));
  };

  return (
    <div className="app-shell">
      <aside className={`sidebar ${sidebarCollapsed ? "collapsed" : ""}`}>
        <div className="brand-row">
          <div className="brand-left">
            <div className="brand-icon" title="AI VoiceGuard">
              <ShieldCheck size={20} />
            </div>
            {!sidebarCollapsed && (
              <div className="brand-text">
                <div className="brand-title">AI VoiceGuard</div>
                <div className="brand-sub">Safety & Invariant Suite</div>
              </div>
            )}
          </div>
          <button
            className="collapse-btn"
            onClick={() => setSidebarCollapsed((c) => !c)}
            title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {sidebarCollapsed ? <ChevronRight size={15} /> : <ChevronLeft size={15} />}
          </button>
        </div>

        <nav className="nav-list">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.key}
                className={`nav-item ${page === item.key ? "active" : ""}`}
                onClick={() => setPage(item.key)}
                title={item.label}
              >
                <Icon size={17} style={{ flexShrink: 0 }} />
                {!sidebarCollapsed && <span className="nav-label">{item.label}</span>}
              </button>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12, justifyContent: sidebarCollapsed ? "center" : "flex-start" }}>
            <Activity size={14} color={backendHealthy ? "#4ade80" : "#f87171"} style={{ flexShrink: 0 }} />
            {!sidebarCollapsed && (
              <span className="sidebar-footer-details">
                API: <strong style={{ color: backendHealthy ? "#4ade80" : "#f87171" }}>{backendHealthy ? "Connected" : "Offline"}</strong>
              </span>
            )}
          </div>
          {!sidebarCollapsed && metrics && (
            <div className="sidebar-footer-details" style={{ fontSize: 11.5, color: "var(--warm-grey)", lineHeight: 1.5 }}>
              Monitored: {metrics.total_calls_processed.toLocaleString()} calls
              <br />
              Pending Review: {metrics.pending_human_reviews}
            </div>
          )}
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-title">
            <h1>{NAV_ITEMS.find((i) => i.key === page)?.label}</h1>
            <p>AI Voice Agent Safety & Invariant Verification • 100k Daily Call Scale</p>
          </div>
          <div className="topbar-actions">
            <span className="badge badge-neutral">
              {reviewerId} • {reviewerRole}
            </span>
            <button className="btn btn-primary" onClick={refreshMetrics}>
              <RefreshCw size={14} /> Refresh Telemetry
            </button>
          </div>
        </header>

        <main className="page-content">
          {error && <div className="alert alert-error">{error}</div>}
          {!metrics ? (
            <div className="card">Loading live telemetry from backend API...</div>
          ) : (
            <>
              {page === "executive" && (
                <ExecutiveDashboard
                  metrics={metrics}
                  backendHealthy={backendHealthy}
                  onSimulate={handleSimulate}
                  simulating={simulating}
                />
              )}
              {page === "explorer" && <ConversationExplorer />}
              {page === "violations" && <SafetyViolations reviewerRole={reviewerRole} />}
              {page === "invariants" && <InvariantMonitoring />}
              {page === "reviews" && (
                <HumanReviewCenter
                  defaultReviewerId={reviewerId}
                  defaultReviewerRole={reviewerRole}
                  onReviewSubmitted={refreshMetrics}
                />
              )}
              {page === "performance" && <PerformanceBenchmarking metrics={metrics} />}
              {page === "audit" && <AuditReports />}
              {page === "settings" && (
                <SettingsPage
                  reviewerId={reviewerId}
                  reviewerRole={reviewerRole}
                  autoRefreshSec={autoRefreshSec}
                  onUpdatePreferences={handleSavePrefs}
                  metrics={metrics}
                  backendHealthy={backendHealthy}
                />
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}

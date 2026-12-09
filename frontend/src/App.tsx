import { Suspense, lazy, useEffect, useRef, useState } from "react";
import { apiFetch } from "./api/client";
import { AICopilot, type ConnStatus } from "./components/AICopilot";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { DataSource, GuideNav, workspaceTools } from "./components/GuideNav";
import { HelpModal } from "./components/HelpModal";
import { ToastProvider } from "./components/Toast";
import { Dashboard } from "./tabs/Dashboard";
import type { ActiveCockpitContext } from "./domain/cockpitContext";

// Heavy tabs are code-split so the initial load (Dashboard) does not pull in
// cytoscape or the large Map module until those tabs are actually opened.
const Ask = lazy(() => import("./tabs/Ask").then((m) => ({ default: m.Ask })));
const Home = lazy(() => import("./components/Home"));
const RecordSearch = lazy(() => import("./components/RecordSearch"));
const Search = lazy(() => import("./components/Search"));
const WorkspaceHome = lazy(() => import("./components/WorkspaceHome"));
const Decisions = lazy(() => import("./tabs/Decisions").then((m) => ({ default: m.Decisions })));
const Documents = lazy(() => import("./tabs/Documents").then((m) => ({ default: m.Documents })));
const FileImportance = lazy(() => import("./tabs/FileImportance").then((m) => ({ default: m.FileImportance })));
const Findings = lazy(() => import("./tabs/Findings").then((m) => ({ default: m.Findings })));
const Map = lazy(() => import("./tabs/Map").then((m) => ({ default: m.Map })));
const Map3D = lazy(() => import("./tabs/Map3D").then((m) => ({ default: m.Map3D })));
const Overlaps = lazy(() => import("./tabs/Overlaps").then((m) => ({ default: m.Overlaps })));
const Waste = lazy(() => import("./tabs/Waste").then((m) => ({ default: m.Waste })));
const Progress = lazy(() => import("./tabs/Progress").then((m) => ({ default: m.Progress })));
const Recommendations = lazy(() => import("./tabs/Recommendations").then((m) => ({ default: m.Recommendations })));
const Settings = lazy(() => import("./tabs/Settings").then((m) => ({ default: m.Settings })));
const WorkspaceScope = lazy(() => import("./tabs/WorkspaceScope").then((m) => ({ default: m.WorkspaceScope })));
const WorkQueue = lazy(() => import("./tabs/WorkQueue").then((m) => ({ default: m.WorkQueue })));

// Screens outside the tool list: they have their own page heading and no guide strip.
const PAGES = ["start", "evidence", "map", "map-2d", "search", "records"] as const;
type Tab = (typeof workspaceTools)[number]["id"] | (typeof PAGES)[number];

function navigate(tab: Tab) {
  window.location.hash = tab;
}

export default function App({ route }: { route: string }) {
  const page = route === "scan-example" ? "changes" : route === "first-project" ? "documents" : route;
  const tool = workspaceTools.find(item => item.id === page);
  const active: Tab = (PAGES as readonly string[]).includes(page) ? page as Tab : tool?.id ?? "dashboard";
  const [graphConfigured, setGraphConfigured] = useState(true);
  const [graphLoaded, setGraphLoaded] = useState(true);
  const [connStatus, setConnStatus] = useState<ConnStatus>("ok");
  const [focusTrigger, setFocusTrigger] = useState(0);
  const [showHelp, setShowHelp] = useState(false);
  const [activeContext, setActiveContext] = useState<ActiveCockpitContext | null>(null);
  const askRef = useRef<HTMLTextAreaElement | null>(null);
  // The AI button's home: the slot a page offers in its title row (the map),
  // otherwise the top bar.
  const [pageCopilotHome, setPageCopilotHome] = useState<HTMLElement | null>(null);
  const [barCopilotHome, setBarCopilotHome] = useState<HTMLElement | null>(null);

  // Connection status + graph setup poll (15s)
  useEffect(() => {
    async function checkStatus() {
      try {
        const r = await apiFetch(`/health`);
        if (!r.ok) { setConnStatus("offline"); return; }
        const d = await r.json();
        setGraphConfigured(!!d.graph_configured);
        setGraphLoaded(!!d.graph_loaded);

        const ol = await apiFetch(`/status/ollama`);
        const olData = await ol.json();
        setConnStatus(olData.connected ? "ok" : "degraded");
      } catch {
        setConnStatus("offline");
      }
    }
    checkStatus();
    const interval = setInterval(checkStatus, 15000);
    return () => clearInterval(interval);
  }, []);

  // Ctrl+K / Cmd+K → focus Ask
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        navigate("ask");
        setFocusTrigger((t) => t + 1);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  function navigateToMapContext(context: ActiveCockpitContext) {
    setActiveContext(context);
    // The 3D map takes a node or a folder; findings, recommendations and
    // decisions still open on the old 2D map until slices M3 to M5.
    navigate(context.kind === "node" || context.kind === "cluster" ? "map" : "map-2d");
  }

  const showSetupBanner = !graphConfigured || !graphLoaded;

  const connDotClass =
    connStatus === "ok" ? "conn-dot conn-ok" :
    connStatus === "degraded" ? "conn-dot conn-degraded" :
    "conn-dot conn-offline";

  const connLabel =
    connStatus === "ok" ? "Connected" :
    connStatus === "degraded" ? "AI offline" :
    "Backend offline";

  const connTitle =
    connStatus === "ok" ? "The backend and the local AI service (Ollama) are answering" :
    connStatus === "degraded" ? "The backend is answering; the local AI service (Ollama) is not" :
    "The backend is not answering";

  return (
    <ToastProvider>
      <div className="cockpit">
        <GuideNav page={active === "map-2d" ? "map" : active}>
          <span className="copilot-home-bar" ref={setBarCopilotHome} />
          <button className="help-btn" type="button" onClick={() => setShowHelp(true)} title="Help" aria-label="Open help">?</button>
          <span className="conn-status" title={connTitle} role="status"><span className={connDotClass} aria-hidden="true" />{connLabel}</span>
        </GuideNav>
        <HelpModal open={showHelp} onClose={() => setShowHelp(false)} />
        {showSetupBanner && ["dashboard", "ask", "settings"].includes(active) && (
          <div className="setup-banner">
            <span>
              {!graphConfigured
                ? "No workspace graph yet."
                : "Workspace graph is not loaded."}
            </span>
            <div className="setup-banner-actions">
              <button
                type="button"
                className="setup-banner-link"
                onClick={() => navigate("scope")}
              >
                Open Scope
              </button>
              <button
                type="button"
                className="setup-banner-link"
                onClick={() => navigate("settings")}
              >
                Settings
              </button>
            </div>
          </div>
        )}
        {active === "map" || active === "map-2d" ? <div className="guide-toolbar">
          <DataSource example={false} view="map"/>
          <p>{active === "map"
            ? "Drag to turn the map, scroll to zoom, and click a point or a line to see what connects it."
            : "Select a group to see the files and connections in your workspace graph."}</p>
        </div> : tool && <div className="guide-toolbar"><p><strong>{tool.label}</strong> · {tool.guide}</p></div>}
        <main className="cockpit-content">
          <Suspense fallback={<div className="tab-loading">Loading…</div>}>
            {active === "start" && <ErrorBoundary tabName="My workspace"><Home /></ErrorBoundary>}
            {active === "evidence" && <ErrorBoundary tabName="Evidence maps"><WorkspaceHome /></ErrorBoundary>}
            {active === "dashboard" && <ErrorBoundary tabName="Command Center"><Dashboard onNavigate={navigate} /></ErrorBoundary>}
            {active === "search" && <ErrorBoundary tabName="Search"><Search key={route} onEvidenceNavigate={navigateToMapContext} /></ErrorBoundary>}
            {active === "records" && <ErrorBoundary tabName="Saved records"><RecordSearch example={false} onEvidenceNavigate={navigateToMapContext}/></ErrorBoundary>}
            {active === "ask" && <ErrorBoundary tabName="Ask"><Ask focusTrigger={focusTrigger} askRef={askRef} onEvidenceNavigate={navigateToMapContext} /></ErrorBoundary>}
            {(active === "documents" || active === "changes") && <ErrorBoundary tabName="Documents"><Documents key={route} /></ErrorBoundary>}
            {active === "scope" && <ErrorBoundary tabName="Workspace Scope"><WorkspaceScope onGenerated={() => navigate("map")} /></ErrorBoundary>}
            {active === "importance" && <ErrorBoundary tabName="Importance Criteria Table"><FileImportance /></ErrorBoundary>}
            {active === "map" && <ErrorBoundary tabName="Map"><Map3D activeContext={activeContext} onActiveContextChange={setActiveContext} copilotHome={setPageCopilotHome} /></ErrorBoundary>}
            {active === "map-2d" && <ErrorBoundary tabName="Old 2D map"><Map activeContext={activeContext} onNavigateScope={() => navigate("scope")} onActiveContextChange={setActiveContext} /></ErrorBoundary>}
            {active === "overlaps" && <ErrorBoundary tabName="Overlaps and gaps"><Overlaps /></ErrorBoundary>}
            {active === "waste" && <ErrorBoundary tabName="Clean-up"><Waste /></ErrorBoundary>}
            {active === "progress" && <ErrorBoundary tabName="Progress"><Progress /></ErrorBoundary>}
            {active === "findings" && <ErrorBoundary tabName="Findings"><Findings /></ErrorBoundary>}
            {active === "decisions" &&<ErrorBoundary tabName="Decisions"><Decisions onActiveContextChange={setActiveContext} /></ErrorBoundary>}
            {active === "recommendations" && <ErrorBoundary tabName="Recommendations"><Recommendations onEvidenceNavigate={navigateToMapContext} /></ErrorBoundary>}
            {active === "work-queue" && <ErrorBoundary tabName="Work Queue"><WorkQueue /></ErrorBoundary>}
            {active === "settings" && <ErrorBoundary tabName="Settings"><Settings onNavigateScope={() => navigate("scope")} /></ErrorBoundary>}
          </Suspense>
        </main>
        <AICopilot activeContext={activeContext} onNavigateSettings={() => navigate("settings")} home={pageCopilotHome ?? barCopilotHome} connStatus={connStatus} />
      </div>
    </ToastProvider>
  );
}

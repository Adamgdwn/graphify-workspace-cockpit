import { useEffect, useRef, type ReactNode } from "react";
import { personalWorkspace } from "../config";
import "./guide.css";

export const workspaceTools = [
  { id: "dashboard", label: "Command Center", guide: "Review the latest signals and choose an item that needs attention." },
  { id: "changes", label: "Scan changes", guide: "Compare the last two document listings and follow a changed file into its evidence." },
  { id: "documents", label: "Documents", guide: "Search for a filename or folder, then open its evidence map." },
  { id: "overlaps", label: "Overlaps and gaps", guide: "Choose two projects to see where they line up, what only one has, and decide what to keep." },
  { id: "findings", label: "Findings", guide: "Inspect overlaps and compare working copies to see which files differ." },
  { id: "decisions", label: "Decisions", guide: "Read the decision history or record why a workspace area needs attention." },
  { id: "recommendations", label: "Recommendations", guide: "Read a proposed action and check the evidence behind it." },
  { id: "work-queue", label: "Work Queue", guide: "Check queued work and inspect an action’s dry run." },
  { id: "ask", label: "Ask", guide: "Enter a name or choose two items to trace their connection." },
  { id: "scope", label: "Scope", guide: "Choose which code folders appear on the workspace map." },
  { id: "importance", label: "Importance Criteria Table", guide: "Inspect the criteria Graphify uses to rank files." },
  { id: "settings", label: "Settings", guide: "Check the active graph, local services and connection settings." },
] as const;

export function GuideNav({ page, example = false, children }: { page: string; example?: boolean; children?: ReactNode }) {
  const menu = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    if (menu.current) menu.current.open = false;
  }, [page, example]);
  const tabs = [
    { label: "Start here", target: "#start", active: page === "start" },
    { label: "Map", target: example ? "#explore" : personalWorkspace ? "#evidence" : "#map", active: page === "map" },
    { label: "Search", target: example ? "#harbor-search" : personalWorkspace ? "#documents" : "#search",
      active: page === "search" || (personalWorkspace && page === "documents") },
  ];
  return <header className="guide-header">
    <a className="ha-brand guide-brand" href="#start" aria-label="Graphify home"><i aria-hidden="true"/>Graphify
      {personalWorkspace && !example && <small>My workspace</small>}
    </a>
    <nav className="guide-tabs" aria-label="Main navigation">{tabs.map(tab =>
      <a key={tab.label} href={tab.target} aria-current={tab.active ? "page" : undefined}>{tab.label}</a>
    )}</nav>
    <div className="guide-utilities">
      <details ref={menu} className="guide-tools" onKeyDown={e => {
        if (e.key === "Escape" && menu.current?.open) {
          menu.current.open = false;
          menu.current.querySelector("summary")?.focus();
        }
      }} onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) e.currentTarget.open = false; }}>
        <summary>Workspace tools</summary>
        <nav aria-label="Workspace tools">{workspaceTools.map(tool =>
          <a key={tool.id} href={"#" + tool.id} aria-current={page === tool.id ? "page" : undefined}
             onClick={() => { if (menu.current) menu.current.open = false; }}>{tool.label}</a>
        )}</nav>
      </details>{children}
    </div>
  </header>;
}

export function DataSource({ example, view }: { example: boolean; view: "map" | "search" }) {
  if (personalWorkspace && !example) return null;
  return <nav className="guide-source" aria-label="Data source">
    <span>Viewing</span>
    <a href={view === "map" ? "#explore" : "#harbor-search"} aria-current={example ? "true" : undefined}>Harbor example</a>
    <a href={view === "map" ? "#map" : "#search"} aria-current={example ? undefined : "true"}>My workspace</a>
  </nav>;
}

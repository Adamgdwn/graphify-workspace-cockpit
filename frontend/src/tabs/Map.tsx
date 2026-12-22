import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiErrorMessage, apiFetch } from "../api/client";
import cytoscape from "cytoscape";
import type { Core } from "cytoscape";
// @ts-ignore
import fcose from "cytoscape-fcose";
// @ts-ignore
import layoutUtilities from "cytoscape-layout-utilities";
import { DECISION_CLASSIFICATIONS, type DecisionClassification } from "../domain/decision";
import type { ActiveCockpitContext } from "../domain/cockpitContext";
import type { Finding, FindingLocation } from "../domain/findings";
import type { ActiveCockpitContextHandler } from "../domain/cockpitContext";
import { rebuildProgressText, type RebuildProgress } from "../domain/rebuildProgress";
import type { WorkspaceScopeProfile } from "../components/WorkspaceScopePicker";
import { WorkingStatus } from "../components/WorkingStatus";
import { MapOverlapPanel } from "../components/MapOverlapPanel";
import { MapSearch } from "../components/MapSearch";
import {
  EMPTY_OVERLAY,
  OVERLAY_STYLES,
  drawOverlay,
  layerOverlay,
  loadOverlapLayer,
  scoreText,
  shareStyle,
  type GhostNode,
  type MapLine,
  type MapOverlay,
  type OverlapLayer,
} from "../components/mapOverlay";
import {
  ALL_EVIDENCE,
  evidencePath,
  evidenceScopeText,
  searchGraph,
  type EvidenceScope,
  type SearchResult,
} from "../domain/evidence";

// ── Extension registration (once per page lifetime) ───────────────────────

let _registered = false;
function ensureExtensions() {
  if (!_registered) {
    cytoscape.use(layoutUtilities);
    cytoscape.use(fcose);
    _registered = true;
  }
}

// ── Types ─────────────────────────────────────────────────────────────────

interface SummaryNode {
  id: string;
  label: string;
  group_type?: "repo" | "module" | "group";
  node_count: number;
  code_count: number;
  doc_count: number;
  rationale_count: number;
  dominant_type: "code" | "document" | "rationale";
  is_drillable: boolean;
  connection_count?: number;
  connection_weight?: number;
  is_gap?: boolean;
  gap_reason?: string;
  gap_type?: GapType | "";
  gap_detail?: string;
  gap_evidence?: string[];
  gap_actions?: string[];
  connections?: SummaryConnection[];
  decision_classification?: DecisionClassification | "";
  decision_count?: number;
  recommendation_count?: number;
  queued_action_count?: number;
  decision_overlay?: DecisionOverlay;
}

type GapType =
  | "truly_isolated"
  | "hidden_by_low_signal_filters"
  | "missing_semantic_extraction"
  | "root_level_docs_only";

interface SummaryEdge {
  source: string;
  target: string;
  weight: number;
  relations: string[];
}

interface SummaryConnection {
  id: string;
  label: string;
  weight: number;
  relations: string[];
}

interface OverlayDecision {
  id: string;
  target_id: string;
  label: string;
  classification: DecisionClassification | string;
  rationale?: string;
  status?: string;
  updated_at?: string;
}

interface OverlayRecommendation {
  id: string;
  title: string;
  mode?: string;
  status?: string;
  summary?: string;
  proposed_action?: string;
  confidence?: number;
  risk?: string;
  effort?: string;
  updated_at?: string;
}

interface OverlayAction {
  id: string;
  source_recommendation_id?: string;
  status?: string;
  action_type?: string;
  description?: string;
  proposed_action_text?: string;
  target_path?: string;
  updated_at?: string;
}

interface DecisionOverlay {
  decision_classification?: DecisionClassification | "";
  decision_count: number;
  recommendation_count: number;
  queued_action_count: number;
  decisions: OverlayDecision[];
  recommendations: OverlayRecommendation[];
  queued_actions: OverlayAction[];
  next_actions?: string[];
}

interface GraphSummary {
  level: "top" | "project";
  project: string | null;
  total_nodes: number;
  hidden_node_count?: number;
  excluded_node_count?: number;
  signal_counts?: Record<string, number>;
  importance_counts?: Record<string, number>;
  workspace_scope?: WorkspaceScopeSummary | null;
  nodes: SummaryNode[];
  edges: SummaryEdge[];
}

interface WorkspaceScopeSummary {
  profile_name?: string;
  root?: string;
  included_paths?: string[];
  excluded_paths?: string[];
  scanned_root_count?: number;
  removed_node_count?: number;
  generated_at?: string | null;
}

interface RebuildStatus {
  status: "idle" | "running" | "complete" | "error";
  last_run: string | null;
  error?: string | null;
  progress?: RebuildProgress | null;
  code?: string | null;
  route?: "evaluating" | "local" | "elevated" | null;
  escalation?: {
    route?: "local" | "elevated";
    decision_source?: string;
    reason?: string;
    backend?: string | null;
    model?: string | null;
  } | null;
}

// Evidence: one scope of the workspace graph (/graph/evidence). Excerpt, purpose,
// metadata and the decision overlay arrive only from /graph/node, for the opened node.
interface FullNode {
  id: string;
  label: string;
  type: "code" | "document" | "rationale";
  cluster: string;
  source_file: string;
  source_location?: string;
  source_root?: string;
  source_root_name?: string;
  repo?: string;
  container?: string;
  relative_path?: string;
  origin?: string;
  metadata?: Record<string, unknown>;
  symbol?: string;
  purpose?: string;
  signal_tier?: "overview" | "important" | "evidence" | "hidden" | "excluded";
  signal_reason?: string;
  importance_tier?: "anchor" | "interface" | "important" | "evidence" | "hidden" | "excluded";
  importance_reason?: string;
  decision_classification?: DecisionClassification | "";
  decision_count?: number;
  recommendation_count?: number;
  queued_action_count?: number;
  decision_overlay?: DecisionOverlay;
  source_excerpt?: {
    start_line: number | null;
    lines: string[];
    unavailable_reason?: string;
  };
}

interface FullEdge {
  source: string;
  target: string;
  relation: string;
  weight: number;
}

interface FullGraph {
  scope?: { kind: string; label?: string };
  truncated?: boolean;
  requestKey?: string;  // the request that loaded it, set client-side
  node_count: number;
  edge_count: number;
  total_node_count?: number;
  visible_node_count?: number;
  hidden_node_count?: number;
  excluded_node_count?: number;
  signal_counts?: Record<string, number>;
  importance_counts?: Record<string, number>;
  include_low_signal?: boolean;
  knowledge_only?: boolean;
  knowledge_hidden_node_count?: number;
  nodes: FullNode[];
  edges: FullEdge[];
}

type Filter = "all" | "code" | "document";
type ViewMode = "summary" | "full";
const FULL_GRAPH_NODE_LIMIT = 15000;
type MapMode = "explore" | "trace" | "overlap" | "review";
type ScopeGateState = "checking" | "ready" | "setup";

function normalizedPathList(values: string[] | undefined): string[] {
  return [...new Set((values ?? []).map((value) => value.trim()).filter(Boolean))].sort();
}

function samePathList(left: string[] | undefined, right: string[] | undefined): boolean {
  const a = normalizedPathList(left);
  const b = normalizedPathList(right);
  return a.length === b.length && a.every((value, index) => value === b[index]);
}

function generatedScopeMatchesProfile(
  generated: WorkspaceScopeSummary | null | undefined,
  profile: WorkspaceScopeProfile | null | undefined,
): boolean {
  if (!profile) return true;
  if (!generated) return false;
  return (
    String(generated.root || "") === profile.root
    && samePathList(generated.included_paths, profile.included_paths)
    && samePathList(generated.excluded_paths, profile.excluded_paths)
  );
}

function shouldOpenExpandedEvidence(summary: GraphSummary, project?: string): boolean {
  const includedCount = summary.workspace_scope?.included_paths?.length ?? 0;
  return (
    !project
    && includedCount >= 1
    && includedCount <= 3
    && summary.nodes.length <= includedCount
    && summary.total_nodes <= FULL_GRAPH_NODE_LIMIT
  );
}

function rebuildGateStatusText(status: RebuildStatus): string {
  const progress = rebuildProgressText(status.progress);
  if (progress) return progress;
  if (status.route === "elevated") {
    const backend = status.escalation?.backend ? ` via ${status.escalation.backend}` : "";
    return `Elevated graph extraction is running${backend}...`;
  }
  if (status.route === "local") return "Local graph generation is running...";
  return "Choosing the graph generation route...";
}

const MAP_MODES: Array<{ id: MapMode; label: string; subLabel: string; hint: string; tooltip: string }> = [
  {
    id: "explore",
    label: "Explore",
    subLabel: "physical map",
    hint: "Browse the physical/structural graph and inspect connected context.",
    tooltip: "Physical map: browse structural workspace connections such as files, imports, dependencies, and graph neighborhoods.",
  },
  {
    id: "trace",
    label: "Trace",
    subLabel: "path",
    hint: "Choose a source and target to see the shortest path between them.",
    tooltip: "Path tracing: pick two nodes and show the shortest route through the graph's links.",
  },
  {
    id: "overlap",
    label: "Overlap",
    subLabel: "findings",
    hint: "Review overlap findings (copies, clones, near duplicates, similar meaning) and show their files on the map.",
    tooltip: "Overlap findings from the last findings scan: triage, create tasks or dismiss, and highlight each finding's files or repositories.",
  },
  {
    id: "review",
    label: "Review",
    subLabel: "evidence",
    hint: "Use all filters, sources, and edge layers for evidence review.",
    tooltip: "Evidence review: combine filters, sources and links while inspecting nodes.",
  },
];

const UNKNOWN_VALUE = "unknown";

function presentValue(value: unknown): string {
  if (value === null || value === undefined) return UNKNOWN_VALUE;
  const text = String(value).trim();
  return text || UNKNOWN_VALUE;
}

function prettyMetadataKey(key: string): string {
  return key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function prettyMetadataValue(value: unknown): string {
  if (Array.isArray(value)) return value.map(prettyMetadataValue).join(", ");
  if (value && typeof value === "object") return JSON.stringify(value);
  return presentValue(value);
}

function metadataEntries(node: FullNode) {
  return Object.entries(node.metadata ?? {})
    .filter(([, value]) => value !== null && value !== undefined && String(value).trim() !== "")
    .filter(([key]) => !["kind", "language"].includes(key))
    .sort(([a], [b]) => a.localeCompare(b));
}

function lowSignalCount(graph: FullGraph | null, summary: GraphSummary | null): number {
  const counts = graph?.signal_counts ?? summary?.signal_counts ?? {};
  return (counts.evidence ?? 0) + (counts.hidden ?? 0);
}

function excludedNodeCount(graph: FullGraph | null, summary: GraphSummary | null): number {
  return graph?.excluded_node_count ?? summary?.excluded_node_count ?? 0;
}

function signalTierLabel(tier?: string): string {
  if (!tier) return "Evidence";
  return tier.replace(/\b\w/g, (c) => c.toUpperCase());
}

function importanceTierLabel(tier?: string): string {
  if (!tier) return "Evidence";
  if (tier === "anchor") return "Anchor";
  if (tier === "interface") return "Interface";
  return tier.replace(/\b\w/g, (c) => c.toUpperCase());
}

// ── Overlap analysis ──────────────────────────────────────────────────────

function relationList(relations?: string[]): string {
  const cleaned = (relations ?? []).map((relation) => relation.trim()).filter(Boolean);
  return cleaned.length ? cleaned.slice(0, 3).join(", ") : "physical links";
}

function gapTypeLabel(type?: string): string {
  if (type === "hidden_by_low_signal_filters") return "Hidden by Filters";
  if (type === "missing_semantic_extraction") return "Needs Extraction";
  if (type === "root_level_docs_only") return "Root Docs";
  if (type === "truly_isolated") return "Isolated";
  return "Gap";
}

function gapAskPrompt(node: SummaryNode): string {
  const evidence = (node.gap_evidence ?? []).map((item) => `- ${item}`).join("\n");
  return [
    `Review the workspace map gap "${node.label}" (${node.id}).`,
    node.gap_detail || node.gap_reason || "No visible group-to-group physical links connect this area.",
    evidence ? `Evidence:\n${evidence}` : "",
    "Should this area be drilled into, monitored, archived, or re-indexed for better relationships?",
  ].filter(Boolean).join("\n\n");
}

const DECISION_META = Object.fromEntries(
  DECISION_CLASSIFICATIONS.map((c) => [c.id, { label: c.label, color: c.color }]),
) as Record<string, { label: string; color: string }>;

function decisionMeta(classification?: string) {
  return classification ? DECISION_META[classification] : undefined;
}

function hasDecisionOverlay(overlay?: DecisionOverlay | null): overlay is DecisionOverlay {
  if (!overlay) return false;
  return Boolean(
    overlay.decision_count
    || overlay.recommendation_count
    || overlay.queued_action_count
    || (overlay.next_actions?.length ?? 0),
  );
}

function overlayStatusText(status?: string): string {
  return presentValue(status).replace(/-/g, " ");
}

function DecisionContextBlock({ overlay }: { overlay?: DecisionOverlay | null }) {
  if (!hasDecisionOverlay(overlay)) return null;
  return (
    <div className="map-decision-context">
      <div className="map-decision-context-head">
        <span>Decision Context</span>
        <strong>
          {overlay.decision_count}D · {overlay.recommendation_count}R · {overlay.queued_action_count}Q
        </strong>
      </div>

      {overlay.decisions.length > 0 && (
        <div className="map-decision-context-section">
          {overlay.decisions.map((decision) => {
            const meta = decisionMeta(decision.classification);
            return (
              <div className="map-decision-context-card" key={decision.id}>
                <div className="map-decision-context-card-head">
                  <span>{decision.label || decision.target_id}</span>
                  {meta && (
                    <strong style={{ color: meta.color, borderColor: meta.color }}>
                      {meta.label}
                    </strong>
                  )}
                </div>
                {decision.rationale && <p>{decision.rationale}</p>}
              </div>
            );
          })}
        </div>
      )}

      {overlay.recommendations.length > 0 && (
        <div className="map-decision-context-section">
          <div className="map-decision-context-label">Recommendations</div>
          {overlay.recommendations.map((rec) => (
            <div className="map-decision-context-card" key={rec.id}>
              <div className="map-decision-context-card-head">
                <span>{rec.title || rec.id}</span>
                <strong>{overlayStatusText(rec.status)}</strong>
              </div>
              {(rec.proposed_action || rec.summary) && (
                <p>{rec.proposed_action || rec.summary}</p>
              )}
            </div>
          ))}
        </div>
      )}

      {overlay.queued_actions.length > 0 && (
        <div className="map-decision-context-section">
          <div className="map-decision-context-label">Queued Actions</div>
          {overlay.queued_actions.map((action) => (
            <div className="map-decision-context-card" key={action.id}>
              <div className="map-decision-context-card-head">
                <span>{action.description || action.action_type || action.id}</span>
                <strong>{overlayStatusText(action.status)}</strong>
              </div>
              {action.proposed_action_text && <p>{action.proposed_action_text}</p>}
            </div>
          ))}
        </div>
      )}

      {overlay.next_actions && overlay.next_actions.length > 0 && (
        <div className="map-decision-next-actions">
          {overlay.next_actions.slice(0, 3).map((action, index) => (
            <span key={`${action}-${index}`}>{action}</span>
          ))}
        </div>
      )}
    </div>
  );
}

function DecisionBadge({ classification }: { classification?: string }) {
  const meta = decisionMeta(classification);
  if (!meta) return null;
  return (
    <span
      className="map-decision-badge"
      style={{ color: meta.color, borderColor: meta.color }}
    >
      {meta.label}
    </span>
  );
}

// ── Cytoscape stylesheet ──────────────────────────────────────────────────

const CY_STYLE: object[] = [
  {
    selector: "node",
    style: {
      width: "data(size)",
      height: "data(size)",
      "background-color": "#182038",
      "border-width": 1.5,
      "border-color": "#283a62",
      label: "data(label)",
      color: "#8aa0c8",
      "text-outline-color": "#070a12",
      "text-outline-width": 2.5,
      "font-family":
        '"JetBrains Mono", "Fira Mono", ui-monospace, "Cascadia Code", monospace',
      "font-size": 11,
      "font-weight": 500,
      "text-valign": "bottom",
      "text-margin-y": 7,
      "min-zoomed-font-size": 7,
    },
  },
  {
    selector: 'node[dominant_type="document"]',
    style: {
      "background-color": "#142830",
      "border-color": "#2a4848",
    },
  },
  {
    selector: 'node[dominant_type="rationale"]',
    style: {
      "background-color": "#2a1e10",
      "border-color": "#5a4020",
    },
  },
  {
    selector: 'node[?god_node]',
    style: {
      "border-color": "#fbbf24",
      "border-width": 5,
      "shadow-blur": 36,
      "shadow-color": "#fbbf24",
      "shadow-opacity": 0.75,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
    },
  },
  {
    selector: 'node[?is_gap]',
    style: {
      "border-color": "#f97316",
      "border-width": 2.5,
      "border-style": "dashed",
    },
  },
  {
    selector: "node:hover",
    style: {
      "border-color": "#6b8cff",
      "border-width": 2.5,
      color: "#c8d8f0",
    },
  },
  {
    selector: "node.selected",
    style: {
      "border-color": "#6b8cff",
      "border-width": 3,
      "shadow-blur": 28,
      "shadow-color": "#6b8cff",
      "shadow-opacity": 0.9,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
      color: "#e8eaf0",
      "background-color": "#1e2e55",
    },
  },
  {
    selector: "node.path-source",
    style: {
      "background-color": "#2e1e00",
      "border-color": "#f5a623",
      "border-width": 3,
      "shadow-blur": 26,
      "shadow-color": "#f5a623",
      "shadow-opacity": 0.95,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
      color: "#f5d280",
    },
  },
  {
    selector: "node.path-target",
    style: {
      "background-color": "#082a18",
      "border-color": "#4ade80",
      "border-width": 3,
      "shadow-blur": 26,
      "shadow-color": "#4ade80",
      "shadow-opacity": 0.95,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
      color: "#90f0b8",
    },
  },
  {
    selector: "node.faded",
    style: { opacity: 0.1 },
  },
  {
    selector: "edge",
    style: {
      "curve-style": "bezier",
      width: "data(edgeWidth)",
      "line-color": "#4f72b8",
      "target-arrow-color": "#5f82c8",
      "target-arrow-shape": "triangle",
      "arrow-scale": 0.75,
      opacity: 0.78,
    },
  },
  {
    selector: "edge.highlighted",
    style: {
      "line-color": "#b8caff",
      "target-arrow-color": "#b8caff",
      opacity: 1,
      width: 4,
      "z-index": 20,
    },
  },
  {
    selector: "edge.path-edge",
    style: {
      "line-color": "#f5a623",
      "target-arrow-color": "#f5a623",
      opacity: 1,
      width: 3,
    },
  },
  {
    selector: "edge.faded",
    style: { opacity: 0.04 },
  },
  // Decision classification glows
  {
    selector: 'node[decision="invest"]',
    style: {
      "border-color": "#4ade80",
      "border-width": 3.5,
      "shadow-blur": 22,
      "shadow-color": "#4ade80",
      "shadow-opacity": 0.65,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
    },
  },
  {
    selector: 'node[decision="client-ready"]',
    style: {
      "border-color": "#f5d280",
      "border-width": 3.5,
      "shadow-blur": 22,
      "shadow-color": "#f5d280",
      "shadow-opacity": 0.65,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
    },
  },
  {
    selector: 'node[decision="monitor"]',
    style: {
      "border-color": "#6b8cff",
      "border-width": 3.5,
      "shadow-blur": 22,
      "shadow-color": "#6b8cff",
      "shadow-opacity": 0.65,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
    },
  },
  {
    selector: 'node[decision="archive"]',
    style: {
      "border-color": "#9ca3af",
      "border-width": 3,
      "shadow-blur": 10,
      "shadow-color": "#9ca3af",
      "shadow-opacity": 0.35,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
      opacity: 0.6,
    },
  },
  {
    selector: 'node[decision="paused"]',
    style: {
      "border-color": "#f97316",
      "border-width": 3.5,
      "shadow-blur": 18,
      "shadow-color": "#f97316",
      "shadow-opacity": 0.55,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
    },
  },
  {
    selector: "node.finding-match",
    style: {
      "border-width": 4,
      "border-color": "#f59e0b",
      "border-opacity": 1,
    },
  },
];

// fcose for project drill-down (multiple connected nodes, real force-directed value)
const FCOSE_LAYOUT = {
  name: "fcose",
  quality: "default",
  randomize: false,
  animate: true,
  animationDuration: 750,
  animationEasing: "ease-out-cubic",
  fit: true,
  padding: 100,
  nodeSeparation: 90,
  nodeRepulsion: () => 130000,
  idealEdgeLength: () => 220,
  edgeElasticity: () => 0.35,
  numIter: 3000,
  packComponents: true,
};

// Compute ring positions: largest node at center, groups of 4 in successive rings.
// Produces a clean hub diagram regardless of edge structure or level.
function buildRingPositions(
  nodes: SummaryNode[]
): Record<string, { x: number; y: number }> {
  const sorted = [...nodes].sort((a, b) => b.node_count - a.node_count);
  const positions: Record<string, { x: number; y: number }> = {};
  // Ring radii: ring1=190, ring2=320, ring3=430
  const RADII = [0, 190, 320, 430];

  sorted.forEach((n, i) => {
    if (i === 0) {
      positions[n.id] = { x: 0, y: 0 };
    } else {
      const ring = Math.ceil(i / 4);
      const ringStart = (ring - 1) * 4 + 1;
      const countInRing = Math.min(4, sorted.length - ringStart);
      const posInRing = i - ringStart;
      const radius = RADII[ring] ?? ring * 150;
      // Stagger rings by 45° so outer nodes sit between inner nodes
      const angleOffset = ring % 2 === 1 ? Math.PI / 4 : 0;
      const angle =
        (posInRing / countInRing) * 2 * Math.PI - Math.PI / 2 + angleOffset;
      positions[n.id] = {
        x: radius * Math.cos(angle),
        y: radius * Math.sin(angle),
      };
    }
  });

  return positions;
}

const PRESET_LAYOUT = {
  name: "preset",
  fit: true,
  padding: 80,
  animate: true,
  animationDuration: 750,
  animationEasing: "ease-out-cubic",
};

function getLayout(_summary: GraphSummary): object {
  // Always use preset layout — ring positions computed in buildElements.
  // This is deterministic and visually clean for any node count.
  return PRESET_LAYOUT;
}

// ── Compute god nodes (top-5 by total edge weight) ───────────────────────

function computeGodNodeIds(edges: SummaryEdge[]): Set<string> {
  const scores: Record<string, number> = {};
  edges.forEach((e) => {
    scores[e.source] = (scores[e.source] ?? 0) + e.weight;
    scores[e.target] = (scores[e.target] ?? 0) + e.weight;
  });
  const sorted = Object.entries(scores).sort((a, b) => b[1] - a[1]);
  return new Set(sorted.slice(0, 5).map(([id]) => id));
}

// ── Element builder ───────────────────────────────────────────────────────

function buildElements(
  summary: GraphSummary,
  decisions: Record<string, string> = {},
  godNodeIds: Set<string> = new Set()
) {
  const ringPositions = buildRingPositions(summary.nodes);

  const nodes = summary.nodes.map((n) => {
    const dec = n.decision_overlay?.decision_classification || n.decision_classification || decisions[n.id];
    return {
      data: {
        id: n.id,
        label: n.label,
        node_count: n.node_count,
        code_count: n.code_count,
        doc_count: n.doc_count,
        dominant_type: n.dominant_type,
        group_type: n.group_type ?? "group",
        is_drillable: n.is_drillable,
        connection_count: n.connection_count ?? 0,
        connection_weight: n.connection_weight ?? 0,
        is_gap: Boolean(n.is_gap),
        decision_count: n.decision_overlay?.decision_count ?? n.decision_count ?? 0,
        recommendation_count: n.decision_overlay?.recommendation_count ?? n.recommendation_count ?? 0,
        queued_action_count: n.decision_overlay?.queued_action_count ?? n.queued_action_count ?? 0,
        // log₂ scaling: 1→36px, 100→66px, 10k→108px, 23k→126px
        size: Math.max(36, Math.min(126, Math.log2(n.node_count + 2) * 15)),
        god_node: godNodeIds.has(n.id),
        ...(dec ? { decision: dec } : {}),
      },
      position: ringPositions[n.id] ?? { x: 0, y: 0 },
    };
  });

  const seen = new Set<string>();
  const edges = summary.edges
    .filter((e) => {
      const key = `${e.source}::${e.target}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    })
    .map((e) => ({
      data: {
        id: `${e.source}::${e.target}`,
        source: e.source,
        target: e.target,
        weight: e.weight,
        edgeWidth: Math.max(1.5, Math.min(9, Math.log(e.weight + 1) * 1.8)),
        relations: e.relations.join(", "),
      },
    }));

  return [...nodes, ...edges];
}

// ── Full-graph helpers ────────────────────────────────────────────────────

const CLUSTER_COLORS: Record<string, string> = {
  backend:   "#3b82f6",
  frontend:  "#0ea5e9",
  docs:      "#f59e0b",
  src:       "#a78bfa",
  lib:       "#34d399",
  scripts:   "#fb923c",
  db:        "#f472b6",
  tests:     "#4ade80",
  test:      "#4ade80",
  other:     "#6b7280",
};

function clusterColor(cluster: string): string {
  if (!cluster || cluster.includes(".")) return CLUSTER_COLORS.other;
  return CLUSTER_COLORS[cluster] ?? CLUSTER_COLORS.other;
}

const FULL_FCOSE_LAYOUT = {
  name: "fcose",
  quality: "default",
  randomize: true,
  animate: true,
  animationDuration: 1200,
  animationEasing: "ease-out-cubic",
  fit: true,
  padding: 60,
  nodeSeparation: 40,
  nodeRepulsion: () => 6500,
  idealEdgeLength: () => 80,
  edgeElasticity: () => 0.45,
  numIter: 2500,
  packComponents: true,
};

const FULL_FAST_LAYOUT = {
  name: "preset",
  fit: true,
  padding: 60,
  animate: false,
};

const FULL_FAST_LAYOUT_NODE_THRESHOLD = 900;
const FULL_FAST_LAYOUT_MULTI_REPO_THRESHOLD = 2;
const FULL_FAST_LAYOUT_EDGE_THRESHOLD = 1600;

const FULL_CONTAINER_LABEL_LIMIT = 36;

function fullNodeRepo(node: FullNode): string {
  return node.repo || node.source_root_name || node.source_root || node.cluster || "workspace";
}

function fullNodeContainer(node: FullNode): string {
  const pathHead = (node.relative_path || node.source_file || "")
    .replace(/\\/g, "/")
    .split("/")
    .filter(Boolean)[0];
  return node.container || pathHead || node.type || "root";
}

function fullNodeGroup(node: FullNode, repoCount: number): string {
  const repo = fullNodeRepo(node);
  const container = fullNodeContainer(node);
  if (repoCount > 1) return `${repo} / ${container}`;
  return container || node.cluster || repo;
}

function visibleFullNodes(full: FullGraph, filter: Filter, selectedClusters: Set<string> | null = null): FullNode[] {
  return full.nodes
    .filter((n) => filter === "all" || n.type === filter)
    .filter((n) => selectedClusters === null || selectedClusters.has(n.cluster));
}

function visibleFullEdgeCount(full: FullGraph, visibleIds: Set<string>): number {
  const seen = new Set<string>();
  let count = 0;
  for (const edge of full.edges) {
    if (!visibleIds.has(edge.source) || !visibleIds.has(edge.target)) continue;
    const key = `${edge.source}::${edge.target}`;
    if (seen.has(key)) continue;
    seen.add(key);
    count += 1;
  }
  return count;
}

function shouldUseFastFullLayout(full: FullGraph, filter: Filter, selectedClusters: Set<string> | null = null): boolean {
  const nodes = visibleFullNodes(full, filter, selectedClusters);
  const visibleIds = new Set(nodes.map((node) => node.id));
  const repoCount = new Set(nodes.map(fullNodeRepo)).size;
  return (
    nodes.length >= FULL_FAST_LAYOUT_NODE_THRESHOLD
    || (repoCount > 1 && nodes.length >= FULL_FAST_LAYOUT_MULTI_REPO_THRESHOLD)
    || visibleFullEdgeCount(full, visibleIds) >= FULL_FAST_LAYOUT_EDGE_THRESHOLD
  );
}

function stableLayoutHash(value: string): number {
  let hash = 0;
  for (let index = 0; index < value.length; index += 1) {
    hash = Math.imul(31, hash) + value.charCodeAt(index) | 0;
  }
  return Math.abs(hash);
}

function nodeCloudRadius(count: number): number {
  if (count <= 1) return 0;
  return Math.max(34, Math.sqrt(count) * 18);
}

type FullPresetLayout = {
  positions: Record<string, { x: number; y: number }>;
  repoLabels: Array<{ id: string; label: string; position: { x: number; y: number } }>;
  containerLabels: Array<{ id: string; label: string; position: { x: number; y: number } }>;
};

function placeNodeCloud(
  nodes: FullNode[],
  centerX: number,
  centerY: number,
  seed: string,
  positions: Record<string, { x: number; y: number }>,
) {
  if (nodes.length === 1) {
    positions[nodes[0].id] = { x: centerX, y: centerY };
    return;
  }

  const goldenAngle = Math.PI * (3 - Math.sqrt(5));
  const angleOffset = (stableLayoutHash(seed) % 628) / 100;
  nodes.forEach((node, index) => {
    const radius = 18 * Math.sqrt(index + 1);
    const angle = index * goldenAngle + angleOffset;
    positions[node.id] = {
      x: centerX + Math.cos(angle) * radius,
      y: centerY + Math.sin(angle) * radius,
    };
  });
}

function buildFullPresetLayout(nodes: FullNode[]): FullPresetLayout {
  const repos = new globalThis.Map<string, FullNode[]>();
  for (const node of nodes) {
    const key = fullNodeRepo(node);
    const bucket = repos.get(key);
    if (bucket) bucket.push(node);
    else repos.set(key, [node]);
  }

  const repoLayouts = [...repos.entries()]
    .sort(([repoA, nodesA], [repoB, nodesB]) => nodesB.length - nodesA.length || repoA.localeCompare(repoB))
    .map(([repo, repoNodes]) => {
      const localPositions: Record<string, { x: number; y: number }> = {};
      const containers = new globalThis.Map<string, FullNode[]>();
      for (const node of repoNodes) {
        const key = fullNodeContainer(node);
        const bucket = containers.get(key);
        if (bucket) bucket.push(node);
        else containers.set(key, [node]);
      }

      const groups = [...containers.entries()]
        .sort(([containerA, nodesA], [containerB, nodesB]) => nodesB.length - nodesA.length || containerA.localeCompare(containerB))
        .map(([container, groupNodes]) => ({
          container,
          nodes: [...groupNodes].sort((a, b) => (
            (a.relative_path || a.source_file || a.id).localeCompare(b.relative_path || b.source_file || b.id)
          )),
          radius: nodeCloudRadius(groupNodes.length),
        }));

      const goldenAngle = Math.PI * (3 - Math.sqrt(5));
      const largestRadius = groups[0]?.radius ?? 0;
      const containerLabels: FullPresetLayout["containerLabels"] = [];
      const shouldLabelContainers = groups.length <= FULL_CONTAINER_LABEL_LIMIT;
      groups.forEach((group, index) => {
        const radius = index === 0
          ? 0
          : Math.sqrt(index) * Math.max(180, largestRadius * 0.75 + group.radius + 110);
        const angle = index === 0 ? 0 : index * goldenAngle + (stableLayoutHash(`${repo}:${group.container}`) % 314) / 100;
        const centerX = Math.cos(angle) * radius;
        const centerY = Math.sin(angle) * radius;
        placeNodeCloud(group.nodes, centerX, centerY, `${repo}:${group.container}`, localPositions);
        if (shouldLabelContainers) {
          containerLabels.push({
            id: `container_label_${stableLayoutHash(`${repo}:${group.container}`)}_${index}`,
            label: group.container,
            position: {
              x: centerX,
              y: centerY - group.radius - 34,
            },
          });
        }
      });

      const coords = Object.values(localPositions);
      const minX = Math.min(...coords.map((position) => position.x));
      const maxX = Math.max(...coords.map((position) => position.x));
      const minY = Math.min(...coords.map((position) => position.y));
      const maxY = Math.max(...coords.map((position) => position.y));
      const padding = 140;
      return {
        repo,
        positions: localPositions,
        containerLabels,
        bounds: {
          minX: minX - padding,
          maxX: maxX + padding,
          minY: minY - padding,
          maxY: maxY + padding,
        },
      };
    });

  const positions: Record<string, { x: number; y: number }> = {};
  const repoLabels: FullPresetLayout["repoLabels"] = [];
  const containerLabels: FullPresetLayout["containerLabels"] = [];
  const repoGap = 520;
  const repoWidths = repoLayouts.map((layout) => layout.bounds.maxX - layout.bounds.minX);
  const totalWidth = repoWidths.reduce((sum, width) => sum + width, 0) + repoGap * Math.max(0, repoLayouts.length - 1);
  let cursorX = -totalWidth / 2;

  repoLayouts.forEach((layout, index) => {
    const width = repoWidths[index] ?? 0;
    const offsetX = cursorX - layout.bounds.minX;
    const offsetY = -((layout.bounds.minY + layout.bounds.maxY) / 2);

    for (const [nodeId, position] of Object.entries(layout.positions)) {
      positions[nodeId] = {
        x: position.x + offsetX,
        y: position.y + offsetY,
      };
    }
    repoLabels.push({
      id: `repo_label_${index}_${stableLayoutHash(layout.repo)}`,
      label: layout.repo,
      position: {
        x: (layout.bounds.minX + layout.bounds.maxX) / 2 + offsetX,
        y: layout.bounds.minY + offsetY - 46,
      },
    });
    for (const containerLabel of layout.containerLabels) {
      containerLabels.push({
        id: `${containerLabel.id}_${index}`,
        label: containerLabel.label,
        position: {
          x: containerLabel.position.x + offsetX,
          y: containerLabel.position.y + offsetY,
        },
      });
    }

    cursorX += width + repoGap;
  });

  return { positions, repoLabels, containerLabels };
}

function buildFullElements(
  full: FullGraph,
  filter: Filter,
  selectedClusters: Set<string> | null = null,
  presetLayout: FullPresetLayout | null = null,
) {
  const visibleNodes = visibleFullNodes(full, filter, selectedClusters);
  const visibleIds = new Set(visibleNodes.map((n) => n.id));
  const positions = presetLayout?.positions ?? {};
  const repoCount = new Set(visibleNodes.map(fullNodeRepo)).size;

  const nodes = visibleNodes.map((n) => ({
    data: {
      id: n.id,
      label: n.label,
      type: n.type,
      cluster: n.cluster,
      source_file: n.source_file,
      color: clusterColor(fullNodeGroup(n, repoCount)),
      decision: n.decision_overlay?.decision_classification || n.decision_classification || "",
      decision_count: n.decision_overlay?.decision_count ?? n.decision_count ?? 0,
      recommendation_count: n.decision_overlay?.recommendation_count ?? n.recommendation_count ?? 0,
      queued_action_count: n.decision_overlay?.queued_action_count ?? n.queued_action_count ?? 0,
    },
    ...(positions[n.id] ? { position: positions[n.id] } : {}),
  }));
  const repoLabelNodes = (presetLayout?.repoLabels ?? []).map((repoLabel) => ({
    data: {
      id: repoLabel.id,
      label: repoLabel.label,
      color: "#6b8cff",
    },
    classes: "repo-label",
    position: repoLabel.position,
    selectable: false,
    grabbable: false,
    locked: true,
  }));
  const containerLabelNodes = (presetLayout?.containerLabels ?? []).map((containerLabel) => ({
    data: {
      id: containerLabel.id,
      label: containerLabel.label,
      color: "#6b8cff",
    },
    classes: "container-label",
    position: containerLabel.position,
    selectable: false,
    grabbable: false,
    locked: true,
  }));

  const seen = new Set<string>();
  const edges = full.edges
    .filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target))
    .filter((e) => {
      const k = `${e.source}::${e.target}`;
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    })
    .map((e) => ({
      data: {
        id: `${e.source}::${e.target}`,
        source: e.source,
        target: e.target,
        relation: e.relation,
        edgeWidth: Math.max(1.2, Math.min(3, e.weight * 1.2)),
      },
    }));

  return [...repoLabelNodes, ...containerLabelNodes, ...nodes, ...edges];
}

function applyStructuralEdgeVisibility(cy: Core, showStructural: boolean) {
  cy.batch(() => {
    if (showStructural) cy.edges().removeClass("struct-hidden");
    else cy.edges().not(".map-line").addClass("struct-hidden");
  });
}

function normalizedPath(value: string | undefined): string {
  return (value ?? "").replace(/\\/g, "/");
}

// A file node belongs to a finding location when its path ends with the location's repository-relative path
// and it sits in that repository. A node with a relative path and no repository comes from a single
// repository's graph, so the path alone decides.
function nodeMatchesLocation(node: FullNode, location: FindingLocation): boolean {
  const file = normalizedPath(node.source_file);
  if (file !== location.path && !file.endsWith(`/${location.path}`)) return false;
  // source_root_name is the scanned repository; "repo" is the cockpit's top-level group, a folder on one-repo maps.
  const repo = node.source_root_name;
  if (repo) return repo === location.repo;
  return file.includes(`/${location.repo}/`) || !/^([a-zA-Z]:)?\//.test(file);
}

// A finding location handle from the lookup index: "repo:path", optionally with ":start-end".
// A drive-letter path ("C:/...") is not one: repository names are longer than one character.
function parseLocationHandle(text: string): { repo: string; path: string } | null {
  const match = /^([^:/\\]{2,}):([^:]+?)(?::\d+(?:-\d+)?)?$/.exec(text.trim());
  return match ? { repo: match[1], path: normalizedPath(match[2]) } : null;
}

// The repositories on this map, by folder name, from the generated workspace scope.
function scopeRepoNames(summary: GraphSummary | null): Set<string> {
  return new Set((summary?.workspace_scope?.included_paths ?? [])
    .map((path) => normalizedPath(path).split("/").filter(Boolean).pop() ?? ""));
}

// Find a handle or name on this map. A handle in a repository that is not on the map comes back as
// `elsewhere`, never as a same-named node in another repository.
async function resolveOnMap(
  candidate: string,
  symbol: string,
  scopeRepos: Set<string>,
): Promise<{ found?: SearchResult; elsewhere?: string }> {
  const handle = parseLocationHandle(candidate);
  if (!handle) return { found: (await searchGraph(candidate).catch(() => [])).find((result) => result.exact) };
  if (scopeRepos.size && !scopeRepos.has(handle.repo)) return { elsewhere: handle.repo };
  const inFile = (r: SearchResult) => {
    const path = normalizedPath(r.relative_path);
    return path === handle.path || path.endsWith(`/${handle.path}`);
  };
  // Ask evidence names a symbol in that file: prefer it, then the file's own node.
  const bySymbol = symbol && symbol !== candidate ? (await searchGraph(symbol).catch(() => [])).filter(inFile) : [];
  const byPath = bySymbol.length ? [] : (await searchGraph(handle.path).catch(() => [])).filter(inFile);
  return {
    found: bySymbol.find((r) => r.label === symbol)
      ?? bySymbol[0]
      ?? byPath.find((r) => r.label === handle.path.split("/").pop())
      ?? byPath[0],
  };
}

const MAX_FINDING_GHOSTS = 8;

// One finding drawn on the canvas: its files (Evidence) or groups (Overview) outlined, a line between
// each pair (a star from the first past six), as thick as the finding's score, and a ghost for each file
// that is not on the map or not in this view.
function findingOverlay(
  cy: Core,
  finding: Finding,
  viewMode: ViewMode,
  fullNodeMap: Record<string, FullNode>,
  scopeRepos: Set<string>,
): { overlay: MapOverlay; matched: number; outside: number } {
  const ends: string[] = [];
  const ghosts: GhostNode[] = [];
  const matchedIds: string[] = [];
  for (const location of finding.locations) {
    const onMap = !scopeRepos.size || scopeRepos.has(location.repo);
    const candidates = onMap ? cy.nodes().filter((node: any) => {
      if (node.hasClass("map-ghost")) return false;
      if (viewMode !== "full") {
        // Overview groups are repositories, or one repository's top folders and root files.
        const label = String(node.data("label") ?? "");
        return label === location.repo || label === location.path.split("/")[0] || node.id() === location.repo;
      }
      const full = fullNodeMap[node.id()];
      return Boolean(full) && nodeMatchesLocation(full, location);
    }) : cy.collection();
    let end: string;
    if (candidates.nonempty()) {
      candidates.addClass("finding-match");
      const fileNode = candidates.filter((node: any) => node.data("label") === location.path.split("/").pop());
      end = (fileNode.nonempty() ? fileNode : candidates).first().id();
      if (!matchedIds.includes(end)) matchedIds.push(end);
    } else {
      end = `ghost:${location.handle}`;
      if (ghosts.length >= MAX_FINDING_GHOSTS) continue;
      ghosts.push({ id: end, label: location.path, handle: location.handle, repo: location.repo, onMap });
    }
    if (!ends.includes(end)) ends.push(end);
  }
  const style = shareStyle(finding.score);
  const pairs = ends.length <= 6
    ? ends.flatMap((a, i) => ends.slice(i + 1).map((b) => [a, b] as const))
    : ends.slice(1).map((b) => [ends[0], b] as const);
  const label = scoreText(finding.method, finding.score);
  const lines: MapLine[] = pairs.map(([source, target], index) => ({
    id: `finding:${finding.fingerprint}:${index}`,
    source,
    target,
    ...style,
    label: pairs.length <= 3 || index === 0 ? label : "",
  }));
  return {
    overlay: { ghosts, lines, rings: [], fitTo: matchedIds },
    matched: matchedIds.length,
    outside: ghosts.length,
  };
}

const FULL_CY_STYLE: object[] = [
  {
    selector: "node",
    style: {
      width: 10,
      height: 10,
      "background-color": "data(color)",
      "border-width": 0,
      label: "data(label)",
      color: "#8aa0c8",
      "text-outline-color": "#070a12",
      "text-outline-width": 2,
      "font-family": '"JetBrains Mono", ui-monospace, monospace',
      "font-size": 7,
      "text-valign": "bottom",
      "text-margin-y": 3,
      "min-zoomed-font-size": 9,
    },
  },
  {
    selector: "node:hover",
    style: { "border-width": 2, "border-color": "#fff", width: 13, height: 13 },
  },
  {
    selector: "node.repo-label",
    style: {
      width: 1,
      height: 1,
      "background-opacity": 0,
      "border-width": 0,
      label: "data(label)",
      color: "#c6d4f6",
      "font-family": '"JetBrains Mono", ui-monospace, monospace',
      "font-size": 24,
      "font-weight": 700,
      "min-zoomed-font-size": 0,
      "text-halign": "center",
      "text-valign": "center",
      "text-outline-color": "#070a12",
      "text-outline-opacity": 0.94,
      "text-outline-width": 4,
      "text-transform": "none",
      events: "no",
      opacity: 0.92,
    },
  },
  {
    selector: "node.repo-label:hover",
    style: {
      width: 1,
      height: 1,
      "border-width": 0,
    },
  },
  {
    selector: 'node[decision="invest"]',
    style: {
      "border-color": "#4ade80",
      "border-width": 2.5,
      "shadow-blur": 16,
      "shadow-color": "#4ade80",
      "shadow-opacity": 0.65,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
    },
  },
  {
    selector: 'node[decision="client-ready"]',
    style: {
      "border-color": "#f5d280",
      "border-width": 2.5,
      "shadow-blur": 16,
      "shadow-color": "#f5d280",
      "shadow-opacity": 0.65,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
    },
  },
  {
    selector: 'node[decision="monitor"]',
    style: {
      "border-color": "#6b8cff",
      "border-width": 2.5,
      "shadow-blur": 14,
      "shadow-color": "#6b8cff",
      "shadow-opacity": 0.6,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
    },
  },
  {
    selector: 'node[decision="archive"]',
    style: {
      "border-color": "#9ca3af",
      "border-width": 2,
      "shadow-blur": 8,
      "shadow-color": "#9ca3af",
      "shadow-opacity": 0.35,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
      opacity: 0.62,
    },
  },
  {
    selector: 'node[decision="paused"]',
    style: {
      "border-color": "#f97316",
      "border-width": 2.5,
      "shadow-blur": 14,
      "shadow-color": "#f97316",
      "shadow-opacity": 0.55,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
    },
  },
  {
    selector: "node.selected",
    style: {
      width: 14, height: 14,
      "border-width": 2, "border-color": "#fff",
      "shadow-blur": 16, "shadow-color": "data(color)", "shadow-opacity": 0.9,
      "shadow-offset-x": 0, "shadow-offset-y": 0,
      color: "#e8eaf0",
    },
  },
  {
    selector: "node.path-source",
    style: {
      width: 15,
      height: 15,
      "border-color": "#f5a623",
      "border-width": 3,
      "shadow-blur": 22,
      "shadow-color": "#f5a623",
      "shadow-opacity": 0.9,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
      color: "#f5d280",
    },
  },
  {
    selector: "node.path-target",
    style: {
      width: 15,
      height: 15,
      "border-color": "#4ade80",
      "border-width": 3,
      "shadow-blur": 22,
      "shadow-color": "#4ade80",
      "shadow-opacity": 0.9,
      "shadow-offset-x": 0,
      "shadow-offset-y": 0,
      color: "#90f0b8",
    },
  },
  {
    selector: "node.container-label",
    style: {
      width: 1,
      height: 1,
      "background-opacity": 0,
      "border-width": 0,
      label: "data(label)",
      color: "#c6d4f6",
      "font-family": '"JetBrains Mono", ui-monospace, monospace',
      "font-size": 14,
      "font-weight": 700,
      "min-zoomed-font-size": 0,
      "text-halign": "center",
      "text-valign": "center",
      "text-outline-color": "#070a12",
      "text-outline-width": 2,
      "text-outline-opacity": 0.94,
    },
  },
  {
    selector: "node.faded",
    style: { opacity: 0.08 },
  },
  {
    selector: "edge",
    style: {
      "curve-style": "haystack",
      width: "data(edgeWidth)",
      "line-color": "#78a7ff",
      opacity: 0.84,
    },
  },
  {
    selector: "edge.highlighted",
    style: { "line-color": "#c7d7ff", opacity: 1, width: 3, "z-index": 20 },
  },
  {
    selector: "edge.path-edge",
    style: {
      "line-color": "#f5a623",
      opacity: 1,
      width: 3,
    },
  },
  {
    selector: "edge.faded",
    style: { opacity: 0.03 },
  },
  {
    selector: "edge.struct-hidden",
    style: { opacity: 0 },
  },
  {
    selector: "node.finding-match",
    style: {
      "border-width": 4,
      "border-color": "#f59e0b",
      "border-opacity": 1,
    },
  },
];

// ── Component ─────────────────────────────────────────────────────────────

interface MapProps {
  activeContext?: ActiveCockpitContext | null;
  onNavigateScope?: () => void;
  onActiveContextChange?: ActiveCockpitContextHandler;
}

export function Map({ activeContext, onNavigateScope, onActiveContextChange }: MapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const appliedContextKeyRef = useRef<string | null>(null);
  const scopeProfileRef = useRef<WorkspaceScopeProfile | null>(null);
  const renderCycleRef = useRef(0);
  const rebuildPollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // Refs for cy event handlers — avoids stale closures over React state
  const pathModeRef = useRef(false);
  const pathSourceRef = useRef<string | null>(null);
  const summaryRef = useRef<GraphSummary | null>(null);

  const [viewMode, setViewMode] = useState<ViewMode>("summary");
  const [summary, setSummary] = useState<GraphSummary | null>(null);
  const [fullGraph, setFullGraph] = useState<FullGraph | null>(null);
  const [fullLoading, setFullLoading] = useState(false);
  const [loading, setLoading] = useState(false);
  const [mapRendering, setMapRendering] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<SummaryNode | null>(null);
  const [selectedFull, setSelectedFull] = useState<FullNode | null>(null);
  const [nodeDetail, setNodeDetail] = useState<FullNode | null>(null);
  const [evidenceScope, setEvidenceScope] = useState<EvidenceScope>(ALL_EVIDENCE);
  const [pendingFocusId, setPendingFocusId] = useState<string | null>(null);
  const evidenceRequestRef = useRef(0);
  const [focusFingerprint, setFocusFingerprint] = useState<string | null>(null);
  const [breadcrumb, setBreadcrumb] = useState<string[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const [mapMode, setMapMode] = useState<MapMode>("explore");
  const [pathMode, setPathMode] = useState(false);
  const [pathSource, setPathSource] = useState<string | null>(null);
  const [pathNoRoute, setPathNoRoute] = useState(false);
  // target_id → classification for active decisions
  const [decisions, setDecisions] = useState<Record<string, string>>({});
  const [decisionRecords, setDecisionRecords] = useState<Record<string, { id: string; classification: string }>>({});
  const [savingGapDecision, setSavingGapDecision] = useState<DecisionClassification | null>(null);
  // top-5 nodes by total edge weight
  const [godNodeIds, setGodNodeIds] = useState<Set<string>>(new Set());
  // edge count per god node for tooltip display
  const [godNodeEdgeCounts, setGodNodeEdgeCounts] = useState<Record<string, number>>({});
  // cluster/source selector panel
  const [clusterData, setClusterData] = useState<{
    selection: { sources: string[]; clusters: string[] | null };
    available_clusters: { id: string; node_count: number }[];
    available_sources: string[];
  } | null>(null);
  const [showSourcePanel, setShowSourcePanel] = useState(false);
  const [selectedClusters, setSelectedClusters] = useState<Set<string> | null>(null);
  const [showLowSignal, setShowLowSignal] = useState(false);
  const [knowledgeOnly, setKnowledgeOnly] = useState(false);
  // edge layer toggles
  const [showStructural, setShowStructural] = useState(true);
  // Overlap mode: overlap findings from the lookup index; the rules are server-side
  const [showOverlap, setShowOverlap] = useState(false);
  const [shownFinding, setShownFinding] = useState<Finding | null>(null);
  // Lines and ghosts over the canvas: one shown finding, outside evidence, or the Overview overlap layer.
  const [shownFindingOverlay, setShownFindingOverlay] = useState<MapOverlay>(EMPTY_OVERLAY);
  const [evidenceOverlay, setEvidenceOverlay] = useState<MapOverlay>(EMPTY_OVERLAY);
  const [overlapLayer, setOverlapLayer] = useState<OverlapLayer | null>(null);
  const [layerSelection, setLayerSelection] = useState<{ label: string; fingerprints: string[] } | null>(null);
  const [focusNotice, setFocusNotice] = useState<{ tone: "info" | "warn"; text: string } | null>(null);
  const [scopeGate, setScopeGate] = useState<ScopeGateState>("checking");
  const [scopeGateReason, setScopeGateReason] = useState("Choose folders before generating a workspace map.");
  const [canGenerateScopeMap, setCanGenerateScopeMap] = useState(false);
  const [generatingScopeMap, setGeneratingScopeMap] = useState(false);

  const showStructuralRef = useRef(true);

  const fullNodeMap = useMemo(
    () => Object.fromEntries(fullGraph?.nodes.map((n) => [n.id, n]) ?? []) as Record<string, FullNode>,
    [fullGraph],
  );
  // Keep refs current
  useEffect(() => { pathModeRef.current = pathMode; }, [pathMode]);
  useEffect(() => { pathSourceRef.current = pathSource; }, [pathSource]);
  useEffect(() => { summaryRef.current = summary; }, [summary]);
  useEffect(() => { showStructuralRef.current = showStructural; }, [showStructural]);

  function beginMapRender() {
    renderCycleRef.current += 1;
    setMapRendering(true);
    return renderCycleRef.current;
  }

  function finishMapRender(renderCycle: number) {
    const clearRendering = () => {
      if (renderCycleRef.current === renderCycle) {
        setMapRendering(false);
      }
    };
    requestAnimationFrame(() => {
      requestAnimationFrame(clearRendering);
    });
    window.setTimeout(clearRendering, 250);
  }

  function cancelMapRender(renderCycle: number) {
    if (renderCycleRef.current === renderCycle) {
      setMapRendering(false);
    }
  }

  useEffect(() => {
    if (!mapRendering || loading || fullLoading) return;
    const watchdog = window.setTimeout(() => {
      const cy = cyRef.current;
      const destroyed = Boolean((cy as any)?.destroyed?.());
      if (error || !cy || destroyed || cy.elements().length > 0) {
        setMapRendering(false);
      }
    }, 12000);
    return () => window.clearTimeout(watchdog);
  }, [error, fullGraph, fullLoading, loading, mapRendering, summary, viewMode]);

  function normalizeLookup(value: string) {
    return value.trim().toLowerCase().replace(/\s+/g, " ");
  }

  function handlePathNodeTap(cy: Core, node: any, nodeId: string): boolean {
    if (!pathModeRef.current) return false;
    const src = pathSourceRef.current;

    if (!src) {
      cy.nodes().removeClass("path-source path-target");
      cy.elements().removeClass("path-edge faded");
      node.addClass("path-source");
      setPathSource(nodeId);
      setPathNoRoute(false);
      return true;
    }

    if (src === nodeId) return true;

    const source = cy.getElementById(src);
    try {
      const traversalElements = cy.elements().filter((ele: any) => (
        ele.isNode() ? !ele.hasClass("map-ghost") : !ele.hasClass("struct-hidden") && !ele.hasClass("map-line")
      ));
      const dijk = (traversalElements as any).dijkstra({
        root: source,
        weight: () => 1,
      });
      const path = dijk.pathTo(node);

      if (path && path.edges().length > 0) {
        cy.elements().addClass("faded").removeClass("path-source path-target path-edge");
        path.removeClass("faded");
        path.nodes().first().addClass("path-source");
        path.nodes().last().addClass("path-target");
        path.edges().addClass("path-edge");
        setPathNoRoute(false);
      } else {
        cy.elements().removeClass("faded path-source path-target path-edge");
        setPathNoRoute(true);
      }
    } catch {
      cy.elements().removeClass("faded path-source path-target path-edge");
      setPathNoRoute(true);
    }

    setPathSource(null);
    setPathMode(false);
    return true;
  }

  function evidenceCandidates(context: ActiveCockpitContext): string[] {
    if (context.kind !== "node") return [];
    const raw = [context.nodeId, context.label ?? ""].filter(Boolean);
    return [...new Set(raw.flatMap((value) => {
      const withoutScore = value.replace(/\s+\(\d+%?\)\s*$/, "");
      return [value, withoutScore, ...withoutScore.split(/\s*(?:↔|<--|-->|→|->)\s*/)];
    }).map((value) => value.trim()).filter(Boolean))];
  }

  function contextLabel(context: ActiveCockpitContext) {
    if (context.kind === "node") return context.label || context.nodeId;
    if (context.kind === "cluster") return context.label || context.clusterId;
    if (context.kind === "overlap-finding") return context.locations[0] ?? context.fingerprint;
    if (context.kind === "recommendation") return context.label || context.recommendationId;
    return context.label || context.targetId;
  }

  function contextSourceLabel(context: ActiveCockpitContext) {
    return context.source === "ask" ? "Ask evidence"
      : context.source === "recommendations" ? "Recommendation evidence"
      : context.source === "dashboard" ? "Command Center"
      : context.source === "decisions" ? "Decision"
      : "Map context";
  }

  function contextKey(context: ActiveCockpitContext) {
    return JSON.stringify(context);
  }

  function focusVisibleNode(nodeId: string, notice: string) {
    const cy = cyRef.current;
    if (!cy) return false;
    const node = cy.getElementById(nodeId);
    if (!node || node.empty()) return false;
    cy.batch(() => {
      cy.nodes().removeClass("selected");
      cy.edges().removeClass("highlighted");
      node.addClass("selected");
      node.connectedEdges().addClass("highlighted");
    });
    cy.animate({ center: { eles: node }, zoom: Math.max(cy.zoom(), 1.8) }, { duration: 450 });
    setFocusNotice({ tone: "info", text: notice });
    return true;
  }

  // Fetch decisions (non-critical — silently ignored if backend down)
  useEffect(() => {
    apiFetch(`/decisions`)
      .then((r) => (r.ok ? r.json() : []))
      .then((list: Array<{ id: string; target_id: string; classification: string; status: string }>) => {
        const map: Record<string, string> = {};
        const records: Record<string, { id: string; classification: string }> = {};
        list.filter((d) => d.status === "active").forEach((d) => {
          map[d.target_id] = d.classification;
          records[d.target_id] = { id: d.id, classification: d.classification };
        });
        setDecisions(map);
        setDecisionRecords(records);
      })
      .catch(() => {});
  }, []);

  // Fetch cluster/source selection data
  useEffect(() => {
    apiFetch(`/cluster-selection`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!data) return;
        setClusterData(data);
        const sel = data.selection?.clusters;
        setSelectedClusters(sel ? new Set<string>(sel) : null);
      })
      .catch(() => {});
  }, []);

  // Overlap mode: outline the shown finding's files (or groups), with lines sized by its score and
  // ghosts for files that are not on this map or not in this view.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy || mapRendering) return;  // wait for the canvas the current view builds
    cy.nodes().removeClass("finding-match");
    if (!shownFinding) {
      setShownFindingOverlay(EMPTY_OVERLAY);
      return;
    }
    const { overlay, matched, outside } = findingOverlay(cy, shownFinding, viewMode, fullNodeMap, scopeRepoNames(summary));
    setShownFindingOverlay(overlay);
    const where = viewMode === "full" ? `node${matched === 1 ? "" : "s"}` : `group${matched === 1 ? "" : "s"}`;
    const away = outside ? `; the dashed line${outside === 1 ? " goes" : "s go"} to ${outside} file${outside === 1 ? "" : "s"} outside this view` : "";
    setFocusNotice({
      tone: "info",
      text: `${scoreText(shownFinding.method, shownFinding.score)}: ${matched} ${where} on the map${away}.`,
    });
  }, [shownFinding, viewMode, fullNodeMap, summary, mapRendering]);

  // The Overview overlap layer: lines between groups, as heavy as the findings they share.
  useEffect(() => {
    if (!showOverlap || viewMode !== "summary" || !summary) return;
    let cancelled = false;
    loadOverlapLayer(summary.project)
      .then((layer) => { if (!cancelled) setOverlapLayer(layer); })
      .catch(() => { if (!cancelled) setOverlapLayer(null); });
    return () => { cancelled = true; };
  }, [showOverlap, viewMode, summary]);

  const overlay = useMemo<MapOverlay>(() => {
    if (shownFinding) return shownFindingOverlay;
    if (evidenceOverlay.lines.length || evidenceOverlay.ghosts.length) return evidenceOverlay;
    if (showOverlap && viewMode === "summary" && overlapLayer?.status === "ok") {
      const labels = Object.fromEntries((summary?.nodes ?? []).map((node) => [node.id, node.label]));
      return { ...layerOverlay(overlapLayer, (id) => labels[id] ?? id.replace(/^outside:/, "")), fitTo: [] };
    }
    return EMPTY_OVERLAY;
  }, [shownFinding, shownFindingOverlay, evidenceOverlay, showOverlap, viewMode, overlapLayer, summary]);

  // Draw the overlay on the current canvas, and open what its ghosts and layer lines point to.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy || mapRendering) return;
    drawOverlay(cy, overlay);
    const onGhost = (e: any) => {
      const ghost = e.target;
      const label = String(ghost.data("label") ?? "").split("\n")[0];
      if (ghost.data("onMap") && ghost.data("handle")) {
        void openOnMap(String(ghost.data("handle")), label);
        return;
      }
      setFocusNotice({ tone: "info", text: `${label} is in ${ghost.data("repo")}, which is not on this map.` });
    };
    const onLine = (e: any) => {
      const fingerprints = (e.target.data("fingerprints") ?? []) as string[];
      if (!fingerprints.length) return;
      setLayerSelection({ label: String(e.target.data("title") ?? ""), fingerprints });
      setShowOverlap(true);
    };
    cy.on("tap", "node.map-ghost", onGhost);
    cy.on("tap", "edge.map-line", onLine);
    return () => {
      cy.off("tap", "node.map-ghost", onGhost);
      cy.off("tap", "edge.map-line", onLine);
    };
  }, [overlay, mapRendering, viewMode, summary, fullGraph]); // eslint-disable-line react-hooks/exhaustive-deps

  // Toggle structural edges on/off (class swap — no layout restart)
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy || viewMode !== "full") return;
    applyStructuralEdgeVisibility(cy, showStructural);
  }, [showStructural, viewMode]);

  // Recompute god nodes whenever summary changes
  useEffect(() => {
    if (!summary) return;
    const scores: Record<string, number> = {};
    summary.edges.forEach((e) => {
      scores[e.source] = (scores[e.source] ?? 0) + e.weight;
      scores[e.target] = (scores[e.target] ?? 0) + e.weight;
    });
    const sorted = Object.entries(scores).sort((a, b) => b[1] - a[1]);
    setGodNodeIds(new Set(sorted.slice(0, 5).map(([id]) => id)));
    setGodNodeEdgeCounts(Object.fromEntries(sorted.slice(0, 5)));
  }, [summary]);

  const loadWorkspaceScopeProfile = useCallback(async (): Promise<WorkspaceScopeProfile | null> => {
    const response = await apiFetch(`/workspace-scope`);
    if (!response.ok) throw new Error(await apiErrorMessage(response));
    const data = await response.json() as { profile: WorkspaceScopeProfile | null };
    scopeProfileRef.current = data.profile;
    return data.profile;
  }, []);

  const fetchSummary = useCallback(async (
    project?: string,
    label?: string,
    expectedScope?: WorkspaceScopeProfile | null,
  ) => {
    setLoading(true);
    setError(null);
    setSelected(null);
    setSelectedFull(null);
    setFullGraph(null);
    setEvidenceScope(ALL_EVIDENCE);
    setEvidenceOverlay(EMPTY_OVERLAY);
    setPendingFocusId(null);
    setFilter("all");
    setPathMode(false);
    setPathSource(null);
    setPathNoRoute(false);
    setFocusNotice(null);
    try {
      const qs = project ? `?project=${encodeURIComponent(project)}` : "";
      const res = await apiFetch(`/graph/summary${qs}`);
      if (!res.ok) {
        const message = await apiErrorMessage(res);
        if (res.status === 503 && message.startsWith("Graph not found:") && scopeProfileRef.current) {
          setCanGenerateScopeMap(true);
          setScopeGate("setup");
          setScopeGateReason("Your folder selection is saved. Generate its map now, or review the selected folders first.");
          return;
        }
        throw new Error(message);
      }
      const data: GraphSummary = await res.json();
      const scopeToCheck = expectedScope ?? scopeProfileRef.current;
      if (!generatedScopeMatchesProfile(data.workspace_scope, scopeToCheck)) {
        setSummary(null);
        setFullGraph(null);
        setScopeGate("setup");
        setCanGenerateScopeMap(Boolean(scopeToCheck));
        setScopeGateReason(
          "The selected workspace scope has not been generated yet. Generate the map to show only the selected folders and exclusions.",
        );
        return;
      }
      setCanGenerateScopeMap(false);
      setMapRendering(true);
      setSummary(data);
      setBreadcrumb(project ? [label || project] : []);
      if (data.total_nodes > 0 && shouldOpenExpandedEvidence(data, project)) {
        setViewMode("full");
        setFocusNotice({
          tone: "info",
          text: `Opening the expanded evidence map for ${data.total_nodes.toLocaleString()} visible nodes in this selected workspace scope.`,
        });
      } else {
        setViewMode("summary");
      }
      if (!project && data.total_nodes > FULL_GRAPH_NODE_LIMIT) {
        setFocusNotice({
          tone: "warn",
          text: `Overview is ready. This scope has ${data.total_nodes.toLocaleString()} visible nodes, more than Evidence draws at once (${FULL_GRAPH_NODE_LIMIT.toLocaleString()}). Select a group and choose Open in Evidence, or find a file or symbol.`,
        });
      }
      setScopeGate("ready");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setMapRendering(false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function checkWorkspaceScope() {
      setScopeGate("checking");
      try {
        const profile = await loadWorkspaceScopeProfile();
        if (cancelled) return;
        if (!profile) {
          setCanGenerateScopeMap(false);
          setScopeGate("setup");
          setScopeGateReason("No workspace scope is selected yet. Select folders in Workspace Scope, then generate the map.");
          return;
        }
        setScopeGate("ready");
        void fetchSummary(undefined, undefined, profile);
      } catch (e) {
        if (cancelled) return;
        setCanGenerateScopeMap(false);
        setScopeGate("setup");
        setScopeGateReason(e instanceof Error ? e.message : "Workspace scope is unavailable. Inspect a folder before generating the map.");
      }
    }
    void checkWorkspaceScope();
    return () => { cancelled = true; };
  }, [fetchSummary, loadWorkspaceScopeProfile]);

  const stopRebuildPolling = useCallback(() => {
    if (!rebuildPollRef.current) return;
    clearInterval(rebuildPollRef.current);
    rebuildPollRef.current = null;
  }, []);

  const handleRebuildComplete = useCallback(async () => {
    stopRebuildPolling();
    setGeneratingScopeMap(false);
    const refreshedProfile = await loadWorkspaceScopeProfile().catch(() => scopeProfileRef.current);
    await fetchSummary(undefined, undefined, refreshedProfile ?? scopeProfileRef.current);
  }, [fetchSummary, loadWorkspaceScopeProfile, stopRebuildPolling]);

  const handleRebuildError = useCallback((message: string) => {
    stopRebuildPolling();
    setGeneratingScopeMap(false);
    setCanGenerateScopeMap(Boolean(scopeProfileRef.current));
    setScopeGate("setup");
    setScopeGateReason(message);
  }, [stopRebuildPolling]);

  // Poll the server-side rebuild status on an interval. The rebuild itself runs
  // in a backend daemon thread, so the work survives this tab being backgrounded,
  // throttled, or discarded. Using setInterval (rather than an inline await-loop
  // bound to one call) lets the mount re-attach and the visibility catch-up below
  // resume watching the same running job.
  const pollRebuildStatus = useCallback(() => {
    stopRebuildPolling();
    const tick = async () => {
      try {
        const statusResponse = await apiFetch(`/graph/rebuild/status`);
        if (!statusResponse.ok) throw new Error(await apiErrorMessage(statusResponse));
        const status = await statusResponse.json() as RebuildStatus;
        if (status.status === "running") {
          setScopeGateReason(rebuildGateStatusText(status));
        } else if (status.status === "complete") {
          await handleRebuildComplete();
        } else if (status.status === "error") {
          handleRebuildError(status.error || "Graph generation failed");
        }
      } catch (error) {
        handleRebuildError(error instanceof Error ? error.message : "Lost graph generation status.");
      }
    };
    rebuildPollRef.current = setInterval(() => { void tick(); }, 2000);
    void tick(); // immediate fetch so a fresh attach/return doesn't wait a full interval
  }, [handleRebuildComplete, handleRebuildError, stopRebuildPolling]);

  const handleGenerateScopeMap = useCallback(async () => {
    if (generatingScopeMap) return;
    setGeneratingScopeMap(true);
    setCanGenerateScopeMap(false);
    setError(null);
    setScopeGate("setup");
    setScopeGateReason("Generating the selected workspace map...");
    try {
      const profile = scopeProfileRef.current ?? await loadWorkspaceScopeProfile();
      if (!profile) {
        setGeneratingScopeMap(false);
        setScopeGateReason("No workspace scope is selected yet. Select folders in Workspace Scope, then generate the map.");
        return;
      }

      const response = await apiFetch(`/graph/rebuild`, { method: "POST" });
      if (!response.ok) {
        const message = await apiErrorMessage(response);
        if (!message.toLowerCase().includes("already in progress")) {
          throw new Error(message);
        }
        setScopeGateReason("Rebuild already in progress. Watching for completion...");
      }

      pollRebuildStatus();
    } catch (e) {
      handleRebuildError(e instanceof Error ? e.message : "Graph generation failed");
    }
  }, [generatingScopeMap, handleRebuildError, loadWorkspaceScopeProfile, pollRebuildStatus]);

  // Re-attach to an in-flight rebuild on mount, and catch up immediately when the
  // tab becomes visible again. A backgrounded/discarded tab never stops the work
  // (it runs in a backend daemon thread); this just reconnects the UI to it.
  useEffect(() => {
    let cancelled = false;
    apiFetch(`/graph/rebuild/status`)
      .then((r) => (r.ok ? r.json() : null))
      .then((status: RebuildStatus | null) => {
        if (cancelled || !status || status.status !== "running") return;
        setGeneratingScopeMap(true);
        setCanGenerateScopeMap(false);
        setScopeGate("setup");
        setScopeGateReason(rebuildGateStatusText(status));
        pollRebuildStatus();
      })
      .catch(() => {});

    const onVisibilityChange = () => {
      // When the tab regains focus while a rebuild is being watched, fetch right
      // away instead of waiting out a background-throttled interval.
      if (document.visibilityState === "visible" && rebuildPollRef.current) {
        pollRebuildStatus();
      }
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      cancelled = true;
      document.removeEventListener("visibilitychange", onVisibilityChange);
      stopRebuildPolling();
    };
  }, [pollRebuildStatus, stopRebuildPolling]);

  const evidenceRequest = evidencePath(
    evidenceScope,
    { includeLowSignal: showLowSignal, knowledgeOnly },
    FULL_GRAPH_NODE_LIMIT,
  );

  const fetchFullGraph = useCallback(async () => {
    if (fullGraph?.requestKey === evidenceRequest) return; // already loaded
    const request = ++evidenceRequestRef.current;
    setFullLoading(true);
    try {
      const res = await apiFetch(evidenceRequest);
      if (request !== evidenceRequestRef.current) return; // a newer scope was asked for
      if (res.status === 413) {
        setViewMode("summary");
        setFocusNotice({ tone: "warn", text: await apiErrorMessage(res) });
        return;
      }
      if (!res.ok) throw new Error(await apiErrorMessage(res));
      const data: FullGraph = await res.json();
      if (request !== evidenceRequestRef.current) return;
      setMapRendering(true);
      setFullGraph({ ...data, requestKey: evidenceRequest });
    } catch (e) {
      if (request !== evidenceRequestRef.current) return;
      setError(e instanceof Error ? e.message : String(e));
      setMapRendering(false);
    } finally {
      if (request === evidenceRequestRef.current) setFullLoading(false);
    }
  }, [evidenceRequest, fullGraph]);

  function openEvidence(scope: EvidenceScope, focusId: string | null = null) {
    setEvidenceOverlay(EMPTY_OVERLAY);
    setEvidenceScope(scope);
    setPendingFocusId(focusId);
    if (focusId) setFilter("all");
    setSelected(null);
    setSelectedFull(null);
    setPathMode(false);
    setPathNoRoute(false);
    setViewMode("full");
  }

  async function openOnMap(handle: string, label: string) {
    const { found, elsewhere } = await resolveOnMap(handle, "", scopeRepoNames(summaryRef.current));
    if (found) {
      setShownFinding(null);
      openEvidence({ kind: "neighbourhood", nodeId: found.id, label: found.label }, found.id);
      return;
    }
    setFocusNotice({
      tone: "warn",
      text: elsewhere ? `${label} is in ${elsewhere}, which is not on this map.` : `${label} is not in the active graph.`,
    });
  }

  // After a scope that was opened for one node has drawn, select that node.
  useEffect(() => {
    if (!pendingFocusId || viewMode !== "full" || mapRendering || fullLoading) return;
    if (fullGraph?.requestKey !== evidenceRequest) return;
    setPendingFocusId(null);
    const node = fullNodeMap[pendingFocusId];
    const cy = cyRef.current;
    if (node && cy && evidenceOverlay.ghosts.length) {
      // A dashed line to outside work: keep the notice that explains it, and frame the node with its
      // ghost once the inspector panel has opened and narrowed the canvas.
      const target = cy.getElementById(node.id);
      if (target.nonempty()) {
        cy.nodes().removeClass("selected");
        target.addClass("selected");
        setSelectedFull(node);
        requestAnimationFrame(() => requestAnimationFrame(() => {
          if (cy.destroyed()) return;
          cy.resize();
          cy.fit(target.union(cy.nodes(".map-ghost")), 90);
        }));
        return;
      }
    }
    if (node && focusVisibleNode(node.id, `Showing ${node.label} and its links.`)) {
      setSelectedFull(node);
      return;
    }
    setFocusNotice({ tone: "warn", text: "That node is hidden by the current filters." });
  }, [pendingFocusId, viewMode, mapRendering, fullLoading, fullGraph, evidenceRequest, fullNodeMap, evidenceOverlay]);

  // The inspector's excerpt, purpose and decisions, for the opened node only.
  useEffect(() => {
    setNodeDetail(null);
    if (!selectedFull) return;
    let cancelled = false;
    apiFetch(`/graph/node?node_id=${encodeURIComponent(selectedFull.id)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((detail: FullNode | null) => { if (!cancelled) setNodeDetail(detail); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [selectedFull]);

  // When switching to full mode, load the full graph once
  useEffect(() => {
    if (viewMode === "full") fetchFullGraph();
  }, [viewMode, fetchFullGraph]);

  // Init / reinit Cytoscape when summary data changes (summary mode only)
  useEffect(() => {
    if (!containerRef.current || !summary || viewMode !== "summary") return;

    ensureExtensions();
    const renderCycle = beginMapRender();
    let renderFinished = false;
    const finishRender = () => {
      if (renderFinished) return;
      renderFinished = true;
      try {
        cy.fit(undefined, 70);
      } catch (err) {
        console.warn("Map render finalization failed", err);
      } finally {
        finishMapRender(renderCycle);
      }
    };

    cyRef.current?.destroy();
    cyRef.current = null;

    const cy = cytoscape({
      container: containerRef.current,
      elements: buildElements(summary, decisions, godNodeIds),
      style: [...CY_STYLE, ...OVERLAY_STYLES] as any,
      pixelRatio: 1,
      minZoom: 0.05,
      maxZoom: 8,
    });

    // Auto-fit after animation so the graph fills the canvas neatly
    const layout = cy.layout(getLayout(summary) as any);
    layout.one("layoutstop", finishRender);
    layout.run();
    const renderFallback = window.setTimeout(finishRender, 12000);

    cy.on("tap", "node", (e: any) => {
      const node = e.target;
      if (node.hasClass("map-ghost")) return;  // the overlay's own tap handler opens it
      const nodeId: string = node.id();

      if (handlePathNodeTap(cy, node, nodeId)) return;

      // Normal tap — select + highlight connected edges
      cy.nodes().removeClass("selected");
      cy.edges().removeClass("highlighted");
      node.addClass("selected");
      node.connectedEdges().addClass("highlighted");

      const nodeData =
        summaryRef.current?.nodes.find((n) => n.id === nodeId) ?? null;
      setSelected(nodeData);
      if (nodeData) {
        onActiveContextChange?.({
          kind: "node",
          source: "map",
          nodeId: nodeData.id,
          label: nodeData.label,
          nodeType: nodeData.dominant_type,
          viewMode: "summary",
        });
      }
    });

    cy.on("tap", (e: any) => {
      if (e.target === cy) {
        cy.nodes().removeClass("selected");
        cy.edges().removeClass("highlighted");
        setSelected(null);
        onActiveContextChange?.(null);
      }
    });

    cyRef.current = cy;
    return () => {
      window.clearTimeout(renderFallback);
      cancelMapRender(renderCycle);
      cy.destroy();
      cyRef.current = null;
    };
  }, [summary, decisions, godNodeIds, viewMode]);

  // Full-graph Cytoscape init
  useEffect(() => {
    if (viewMode !== "full" || !containerRef.current || !fullGraph) return;

    ensureExtensions();
    const renderCycle = beginMapRender();
    let renderFinished = false;
    let fastFinishFrame = 0;
    let fastFinishTimer = 0;

    cyRef.current?.destroy();
    cyRef.current = null;

    const useFastLayout = shouldUseFastFullLayout(fullGraph, filter, selectedClusters);
    const fastPresetLayout = useFastLayout
      ? buildFullPresetLayout(visibleFullNodes(fullGraph, filter, selectedClusters))
      : null;
    const cy = cytoscape({
      container: containerRef.current,
      elements: buildFullElements(fullGraph, filter, selectedClusters, fastPresetLayout),
      style: [...FULL_CY_STYLE, ...OVERLAY_STYLES] as any,
      ...(useFastLayout ? { layout: FULL_FAST_LAYOUT as any } : {}),
      pixelRatio: 1,
      minZoom: 0.02,
      maxZoom: 12,
    });
    if (fastPresetLayout) {
      cy.batch(() => {
        cy.nodes().forEach((node: any) => {
          const position = fastPresetLayout.positions[node.id()]
            ?? fastPresetLayout.repoLabels.find((repoLabel) => repoLabel.id === node.id())?.position
            ?? fastPresetLayout.containerLabels.find((containerLabel) => containerLabel.id === node.id())?.position;
          if (position) node.position(position);
        });
      });
    }
    applyStructuralEdgeVisibility(cy, showStructuralRef.current);

    // Keep region labels at a constant readable screen size.
    // Cytoscape font-size is in model units, so it scales with zoom by
    // default. Counter-scale it against the live zoom level so the label
    // renders at the same on-screen pixel size whether Adam is zoomed in
    // on one repo or zoomed out across the whole comparison.
    const REPO_LABEL_SCREEN_PX = 18;
    const REPO_LABEL_OUTLINE_SCREEN_PX = 3;
    const CONTAINER_LABEL_SCREEN_PX = 12;
    const CONTAINER_LABEL_OUTLINE_SCREEN_PX = 2;
    let repoLabelFrame = 0;
    const syncRepoLabelScale = () => {
      repoLabelFrame = 0;
      const zoom = cy.zoom() || 1;
      cy.nodes(".repo-label").style({
        "font-size": REPO_LABEL_SCREEN_PX / zoom,
        "text-outline-width": REPO_LABEL_OUTLINE_SCREEN_PX / zoom,
      });
      cy.nodes(".container-label").style({
        "font-size": CONTAINER_LABEL_SCREEN_PX / zoom,
        "text-outline-width": CONTAINER_LABEL_OUTLINE_SCREEN_PX / zoom,
      });
    };
    const scheduleRepoLabelScale = () => {
      if (repoLabelFrame) return;
      repoLabelFrame = window.requestAnimationFrame(syncRepoLabelScale);
    };
    cy.on("zoom", scheduleRepoLabelScale);

    const finishRender = () => {
      if (renderFinished) return;
      renderFinished = true;
      try {
        applyStructuralEdgeVisibility(cy, showStructuralRef.current);
        cy.fit(undefined, 40);
        syncRepoLabelScale();
      } catch (err) {
        console.warn("Full map render finalization failed", err);
      } finally {
        finishMapRender(renderCycle);
      }
    };
    let renderFallback = 0;
    if (useFastLayout) {
      fastFinishFrame = window.requestAnimationFrame(finishRender);
      fastFinishTimer = window.setTimeout(finishRender, 250);
    } else {
      const layout = cy.layout(FULL_FCOSE_LAYOUT as any);
      layout.one("layoutstop", finishRender);
      layout.run();
      renderFallback = window.setTimeout(finishRender, 20000);
    }

    cy.on("tap", "node", (e: any) => {
      const node = e.target;
      if (node.hasClass("map-ghost")) return;  // the overlay's own tap handler opens it
      const nodeId: string = node.id();
      if (handlePathNodeTap(cy, node, nodeId)) return;

      cy.nodes().removeClass("selected");
      cy.edges().removeClass("highlighted");
      node.addClass("selected");
      node.connectedEdges().addClass("highlighted");
      const n = fullGraph.nodes.find((n) => n.id === nodeId) ?? null;
      setSelectedFull(n);
      setSelected(null);
      if (n) {
        onActiveContextChange?.({
          kind: "node",
          source: "map",
          nodeId: n.id,
          label: n.label,
          nodeType: n.type,
          clusterId: n.cluster,
          viewMode: "full",
        });
      }
    });

    cy.on("tap", (e: any) => {
      if (e.target === cy) {
        cy.nodes().removeClass("selected");
        cy.edges().removeClass("highlighted");
        setSelectedFull(null);
        onActiveContextChange?.(null);
      }
    });

    cyRef.current = cy;

    return () => {
      window.clearTimeout(renderFallback);
      window.clearTimeout(fastFinishTimer);
      if (fastFinishFrame) window.cancelAnimationFrame(fastFinishFrame);
      if (repoLabelFrame) window.cancelAnimationFrame(repoLabelFrame);
      cancelMapRender(renderCycle);
      cy.destroy();
      cyRef.current = null;
    };
  }, [viewMode, fullGraph, filter, selectedClusters]);

  // Apply cross-tab evidence context once the relevant graph surface is ready.
  useEffect(() => {
    if (!activeContext || activeContext.source === "map") return;
    const key = contextKey(activeContext);
    if (appliedContextKeyRef.current === key) return;

    if (activeContext.kind === "overlap-finding") {
      setMapMode("overlap");
      setShowOverlap(true);
      setSelectedFull(null);
      setSelected(null);
      setFocusFingerprint(activeContext.fingerprint);
      setFocusNotice({
        tone: "info",
        text: `${contextSourceLabel(activeContext)}: ${contextLabel(activeContext)}`,
      });
      appliedContextKeyRef.current = key;
      return;
    }

    if (activeContext.kind !== "node") {
      setFocusNotice({ tone: "warn", text: `${contextSourceLabel(activeContext)} target is not focusable on the Map yet.` });
      appliedContextKeyRef.current = key;
      return;
    }

    // Wait for the Overview: loading it resets the notice and the Evidence scope.
    if (!summary) return;
    appliedContextKeyRef.current = key;
    const requested = contextLabel(activeContext);
    const sourceLabel = contextSourceLabel(activeContext);
    const candidates = evidenceCandidates(activeContext);
    const scopeRepos = scopeRepoNames(summary);
    const symbol = activeContext.label ?? "";
    const anchors = activeContext.anchors ?? [];
    // No cleanup cancel: StrictMode re-runs this effect, and the key check drops a lookup a newer context replaced.
    void (async () => {
      let elsewhere = "";
      let outsideHandle = "";
      for (const candidate of candidates) {
        const result = await resolveOnMap(candidate, symbol, scopeRepos);
        if (appliedContextKeyRef.current !== key) return;
        if (result.elsewhere) {
          elsewhere = result.elsewhere;
          outsideHandle = candidate;
          break;  // a same-named node in another repository would be the wrong one
        }
        if (!result.found) continue;
        setKnowledgeOnly(false);
        setShowOverlap(false);
        setShownFinding(null);
        openEvidence({ kind: "neighbourhood", nodeId: result.found.id, label: result.found.label }, result.found.id);
        setFocusNotice({ tone: "info", text: `${sourceLabel}: ${requested}` });
        return;
      }
      if (elsewhere) {
        // Still draw it: a ghost for the outside target, joined to the first related item that is on the map.
        for (const anchor of anchors) {
          const { found } = await resolveOnMap(anchor, "", scopeRepos);
          if (appliedContextKeyRef.current !== key) return;
          if (!found) continue;
          const ghostId = `ghost:${outsideHandle}`;
          setKnowledgeOnly(false);
          setShowOverlap(false);
          setShownFinding(null);
          openEvidence({ kind: "neighbourhood", nodeId: found.id, label: found.label }, found.id);
          setEvidenceOverlay({
            ghosts: [{
              id: ghostId,
              // A symbol from Ask names itself; a bare handle shows its path, since the ghost names the repository.
              label: symbol && symbol !== outsideHandle ? symbol : parseLocationHandle(outsideHandle)?.path ?? outsideHandle,
              handle: outsideHandle,
              repo: elsewhere,
              onMap: false,
            }],
            lines: [{ id: `evidence:${ghostId}`, source: found.id, target: ghostId, ...shareStyle(0.5), label: "" }],
            rings: [],
            fitTo: [found.id],
          });
          setFocusNotice({
            tone: "info",
            text: `${sourceLabel}: ${requested} is in ${elsewhere}, which is not on this map. The dashed line shows it from ${found.label}.`,
          });
          return;
        }
      } else {
        // Not a node: perhaps an Overview group (a repository or folder).
        const wanted = new Set(candidates.map(normalizeLookup));
        const group = summaryRef.current?.nodes.find((n) => wanted.has(normalizeLookup(n.id)) || wanted.has(normalizeLookup(n.label)));
        if (group) {
          setShowOverlap(false);
          setShownFinding(null);
          openEvidence({ kind: "group", project: summaryRef.current?.project ?? null, group: group.id, label: group.label });
          setFocusNotice({ tone: "info", text: `${sourceLabel}: ${requested}` });
          return;
        }
      }
      setFocusNotice({
        tone: "warn",
        text: elsewhere
          ? `${sourceLabel}: ${requested} is in ${elsewhere}, which is not on this map, and nothing it relates to is on the map either.`
          : `${sourceLabel} not found in the active graph: ${requested}`,
      });
    })();
  }, [activeContext, summary]); // eslint-disable-line react-hooks/exhaustive-deps

  // Apply type filter via class toggling (no re-layout) — summary mode only.
  // Full mode re-runs its init effect to rebuild elements via buildFullElements.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy || viewMode === "full") return;
    cy.batch(() => {
      if (filter === "all") {
        cy.elements().removeClass("faded");
      } else {
        cy.elements().addClass("faded");
        const matching = cy.nodes(`[dominant_type = "${filter}"]`);
        matching.removeClass("faded");
        matching.connectedEdges().removeClass("faded");
      }
    });
  }, [filter, viewMode]);

  // Path mode exit — clear all highlights
  useEffect(() => {
    if (!pathMode) {
      const cy = cyRef.current;
      if (cy) {
        cy.elements().removeClass("faded path-source path-target path-edge");
        cy.nodes().removeClass("selected");
        cy.edges().removeClass("highlighted");
      }
      setPathSource(null);
    }
  }, [pathMode]);

  function handleFit() {
    cyRef.current?.fit(undefined, 80);
  }

  function switchMapMode(mode: MapMode) {
    setMapMode(mode);
    setFocusNotice(null);

    if (mode === "trace") {
      setShowOverlap(false);
      setShownFinding(null);
      onActiveContextChange?.(null);
      setSelected(null);
      setSelectedFull(null);
      setPathSource(null);
      setPathNoRoute(false);
      if (broadEvidenceDisabled) {
        setViewMode("summary");
        setFocusNotice({
          tone: "info",
          text: "Tracing on the Overview: open a group in Evidence, or find a file or symbol, to trace file-level paths.",
        });
      } else {
        setViewMode("full");
      }
      setPathMode(true);
      return;
    }

    setPathMode(false);
    setPathNoRoute(false);

    if (mode === "overlap") {
      setShowOverlap(true);
      return;
    }

    setShowOverlap(false);
    setShownFinding(null);
    onActiveContextChange?.(null);
  }

  function handleDrillDown(node: SummaryNode) {
    if (!node.is_drillable) return;
    fetchSummary(node.id, node.label);
  }

  function focusSummaryGroup(nodeId: string) {
    const match = summaryRef.current?.nodes.find((node) => node.id === nodeId);
    if (!match) return;
    focusVisibleNode(nodeId, `Focused ${match.label}.`);
    setSelected(match);
    onActiveContextChange?.({
      kind: "node",
      source: "map",
      nodeId: match.id,
      label: match.label,
      nodeType: match.dominant_type,
      viewMode: "summary",
    });
  }

  async function toggleCluster(clusterId: string) {
    if (!clusterData) return;
    let next: Set<string> | null;
    if (selectedClusters === null) {
      const all = new Set(clusterData.available_clusters.map((c) => c.id));
      all.delete(clusterId);
      next = all;
    } else {
      next = new Set(selectedClusters);
      if (next.has(clusterId)) {
        next.delete(clusterId);
      } else {
        next.add(clusterId);
        if (next.size === clusterData.available_clusters.length) next = null;
      }
    }
    setSelectedClusters(next);
    try {
      await apiFetch(`/cluster-selection`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sources: clusterData.selection.sources, clusters: next ? [...next] : null }),
      });
      fetchSummary();
    } catch {}
  }

  function startPathFrom(nodeId: string) {
    const cy = cyRef.current;
    if (!cy) return;
    setMapMode("trace");
    setShowOverlap(false);
    setShownFinding(null);
    setSelected(null);
    setSelectedFull(null);
    onActiveContextChange?.(null);
    setPathNoRoute(false);
    cy.nodes().removeClass("path-source path-target");
    cy.elements().removeClass("path-edge faded");
    cy.getElementById(nodeId).addClass("path-source");
    setPathSource(nodeId);
    setPathMode(true);
  }

  async function copyGapAskPrompt(node: SummaryNode) {
    try {
      if (!navigator.clipboard) throw new Error("Clipboard unavailable.");
      await navigator.clipboard?.writeText(gapAskPrompt(node));
      setFocusNotice({ tone: "info", text: `Copied Ask prompt for ${node.label}.` });
    } catch {
      setFocusNotice({ tone: "warn", text: "Could not copy the Ask prompt in this browser." });
    }
  }

  async function saveGapDecision(node: SummaryNode, classification: DecisionClassification) {
    setSavingGapDecision(classification);
    const rationale = node.gap_detail || node.gap_reason || "Marked from Map gap triage.";
    const existing = decisionRecords[node.id];
    try {
      const res = await apiFetch(existing ? `/decisions/${encodeURIComponent(existing.id)}` : `/decisions`, {
        method: existing ? "PATCH" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(existing
          ? { classification, rationale, label: node.label, status: "active" }
          : { target_id: node.id, label: node.label, classification, rationale }
        ),
      });
      if (!res.ok) throw new Error(await apiErrorMessage(res));
      const saved = await res.json();
      setDecisions((current) => ({ ...current, [node.id]: saved.classification }));
      setDecisionRecords((current) => ({
        ...current,
        [node.id]: { id: saved.id, classification: saved.classification },
      }));
      const label = DECISION_META[saved.classification]?.label ?? saved.classification;
      setFocusNotice({ tone: "info", text: `${node.label} marked ${label}.` });
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Could not save the decision.";
      setFocusNotice({ tone: "warn", text: message });
    } finally {
      setSavingGapDecision(null);
    }
  }

  const pctCode = selected
    ? Math.round((selected.code_count / Math.max(1, selected.node_count)) * 100)
    : 0;
  const selectedConnections = selected?.connections ?? [];

  const activeMapMode = MAP_MODES.find((mode) => mode.id === mapMode) ?? MAP_MODES[0];
  const inspected = selectedFull && nodeDetail?.id === selectedFull.id ? nodeDetail : selectedFull;
  const hiddenLowSignalCount = lowSignalCount(fullGraph, summary);
  const excludedFromScopeCount = excludedNodeCount(fullGraph, summary);
  const importanceCounts = fullGraph?.importance_counts ?? summary?.importance_counts ?? {};
  const knowledgeAnchorCount = (importanceCounts.anchor ?? 0) + (importanceCounts.interface ?? 0) + (importanceCounts.important ?? 0);
  const knowledgeHiddenCount = fullGraph?.knowledge_hidden_node_count ?? 0;
  const summaryVisibleNodeCount = summary?.total_nodes ?? 0;
  const summaryExceedsEvidenceCap = summaryVisibleNodeCount > FULL_GRAPH_NODE_LIMIT;
  // Evidence for the whole scope is off when it is too big; a group, search or neighbourhood still opens.
  const broadEvidenceDisabled = evidenceScope.kind === "all" && summaryExceedsEvidenceCap;
  const usingFastFullLayout = useMemo(
    () => Boolean(fullGraph && viewMode === "full" && shouldUseFastFullLayout(fullGraph, filter, selectedClusters)),
    [fullGraph, filter, selectedClusters, viewMode],
  );
  const mapWorkPending = loading || (fullLoading && viewMode === "full") || mapRendering;
  const mapWorkLabel = fullLoading && viewMode === "full"
    ? (knowledgeOnly ? "Loading workspace knowledge" : `Loading evidence: ${evidenceScopeText(evidenceScope)}`)
    : mapRendering
      ? "Rendering map"
      : "Building graph summary";
  const mapWorkDetail = mapRendering && !loading && !(fullLoading && viewMode === "full")
    ? usingFastFullLayout
      ? "Arranging selected repos into a folder-level comparison"
      : "Laying out the workspace view"
    : "First load may take a moment";
  const traceLayerText = viewMode === "full" ? "physical evidence" : "summary physical";

  if (scopeGate === "checking") {
    return (
      <div className="map-pane">
        <div className="map-startup-shell">
          <div className="map-overlay map-startup-overlay">
            <WorkingStatus
              label="Checking workspace scope"
              detail="The map waits until scope is known."
            />
          </div>
        </div>
      </div>
    );
  }

  if (scopeGate === "setup") {
    return (
      <div className="map-pane">
        <div className="map-startup-shell">
          <div className="map-overlay map-startup-overlay map-scope-empty">
            {generatingScopeMap ? (
              <WorkingStatus
                label="Generating workspace map"
                detail={scopeGateReason}
              />
            ) : (
              <>
                <span className="map-empty-title">Generate a workspace map first</span>
                <span className="map-overlay-sub">{scopeGateReason}</span>
              </>
            )}
            <div className="map-empty-actions">
              {canGenerateScopeMap && (
                <button
                  type="button"
                  className="settings-upload-btn"
                  onClick={handleGenerateScopeMap}
                  disabled={generatingScopeMap}
                >
                  {generatingScopeMap ? "Generating..." : "Generate Map"}
                </button>
              )}
              <button
                type="button"
                className="settings-upload-btn settings-secondary-btn"
                onClick={onNavigateScope}
                disabled={generatingScopeMap}
              >
                Choose workspace folders
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const sourceSelector = clusterData && clusterData.available_clusters.length > 0 ? (
    <div className="map-source-control">
      <button
        className={`map-source-chip${selectedClusters !== null ? " map-source-chip-partial" : ""}`}
        onClick={() => setShowSourcePanel((s) => !s)}
        title="Select which repositories are shown on the map"
        type="button"
      >
        {selectedClusters === null
          ? `${clusterData.available_clusters.length} repos`
          : `${selectedClusters.size} of ${clusterData.available_clusters.length} repos`}
      </button>
      {showSourcePanel && (
        <div className="map-source-panel">
          <div className="map-source-panel-head">Repositories</div>
          {clusterData.available_clusters.map((c) => {
            const active = selectedClusters === null || selectedClusters.has(c.id);
            return (
              <label key={c.id} className="map-source-row">
                <input
                  type="checkbox"
                  checked={active}
                  onChange={() => toggleCluster(c.id)}
                />
                <span className="map-source-name">{c.id}</span>
                <span className="map-source-count">{c.node_count.toLocaleString()}</span>
              </label>
            );
          })}
          <button className="map-source-done" onClick={() => setShowSourcePanel(false)}>Done</button>
        </div>
      )}
    </div>
  ) : null;

  const typeFilterControls = (
    <div className="map-filter-group" aria-label="Node type filter">
      {(["all", "code", "document"] as Filter[]).map((f) => (
        <button
          key={f}
          className={`map-filter-btn${filter === f ? " map-filter-active" : ""}`}
          onClick={() => setFilter(f)}
          type="button"
        >
          {f === "all" ? "All" : f === "code" ? "Code" : "Docs"}
        </button>
      ))}
    </div>
  );

  const viewModeControls = (
    <div className="map-filter-group" aria-label="Graph view">
      {(["summary", "full"] as ViewMode[]).map((m) => (
        <button
          key={m}
          className={`map-filter-btn${viewMode === m ? " map-filter-active" : ""}`}
          onClick={() => {
            if (m === "full" && broadEvidenceDisabled) {
              setFocusNotice({
                tone: "warn",
                text: `This scope is more than Evidence draws at once (${FULL_GRAPH_NODE_LIMIT.toLocaleString()} nodes). Select a group and choose Open in Evidence, or find a file or symbol.`,
              });
              return;
            }
            setViewMode(m);
            setSelected(null);
            setSelectedFull(null);
            if (m === "full") {
              setKnowledgeOnly(false);
              setPathMode(false);
            }
          }}
          disabled={m === "full" && broadEvidenceDisabled}
          title={
            m === "full" && broadEvidenceDisabled
              ? "Too many nodes for one Evidence view: open a group from its panel, or find a file or symbol."
              : undefined
          }
          type="button"
        >
          {m === "summary" ? "Overview" : fullLoading ? "Loading..." : "Evidence"}
        </button>
      ))}
    </div>
  );

  function setSupportingItems(show: boolean) {
    if (broadEvidenceDisabled) {
      setFocusNotice({
        tone: "warn",
        text: `Low Signal view would load more than ${FULL_GRAPH_NODE_LIMIT.toLocaleString()} visible nodes. Open a group in Evidence first.`,
      });
      return;
    }
    setSelectedFull(null);
    setFullGraph(null);
    setKnowledgeOnly(false);
    setShowLowSignal(show);
    setViewMode("full");
    setPathMode(false);
    setPathNoRoute(false);
  }

  const signalControls = (
    <button
      className={`map-path-btn${showLowSignal ? " map-signal-active" : ""}`}
      onClick={() => setSupportingItems(!showLowSignal)}
      title={
        showLowSignal
          ? "Hide evidence and hidden signal tiers from the default Map"
          : `Temporarily show ${hiddenLowSignalCount.toLocaleString()} evidence and hidden low-signal nodes`
      }
      type="button"
    >
      Low Signal{hiddenLowSignalCount ? ` (${hiddenLowSignalCount.toLocaleString()})` : ""}
    </button>
  );

  const knowledgeControl = (
    <button
      className={`map-path-btn${knowledgeOnly && viewMode === "full" ? " map-knowledge-active" : ""}`}
      onClick={() => {
        const activatingKnowledge = !(knowledgeOnly && viewMode === "full");
        setSelectedFull(null);
        setFullGraph(null);
        setShowLowSignal(false);
        setKnowledgeOnly(activatingKnowledge);
        if (activatingKnowledge) {
          setViewMode("full");
          setPathMode(false);
          setPathNoRoute(false);
        } else if (broadEvidenceDisabled) {
          setViewMode("summary");
          setFocusNotice({
            tone: "warn",
            text: "This scope is too big for one Evidence view. Returned to Overview; open a group in Evidence instead.",
          });
        } else {
          setFocusNotice({ tone: "info", text: "Returning to Evidence view." });
        }
      }}
      title={
        knowledgeOnly && viewMode === "full"
          ? `Showing workspace knowledge anchors and interfaces${knowledgeHiddenCount ? `; ${knowledgeHiddenCount.toLocaleString()} lower-importance visible nodes hidden` : ""}`
          : `Show workspace knowledge lens with ${knowledgeAnchorCount.toLocaleString()} anchors, interfaces, and important boundary nodes`
      }
      type="button"
    >
      Knowledge{knowledgeAnchorCount ? ` (${knowledgeAnchorCount.toLocaleString()})` : ""}
    </button>
  );

  const edgeLayerControls = (
    <>
      <button
        className="map-path-btn"
        onClick={() => {
          if (viewMode !== "full") {
            setViewMode("full");
            setPathMode(false);
            setPathNoRoute(false);
            setShowStructural(true);
            return;
          }
          setShowStructural((s) => !s);
        }}
        title={viewMode === "full" ? "Toggle physical/structural edges" : "Switch to Full graph and show physical/structural edges"}
        style={
          viewMode !== "full"
            ? { opacity: 0.75 }
            : !showStructural
            ? { borderColor: "#2a2a3a", color: "#3a4060", background: "transparent" }
            : { borderColor: "#4a7abf", color: "#4a7abf" }
        }
        type="button"
      >
        Physical
      </button>
    </>
  );

  const overlapControl = (
    <button
      className="map-path-btn"
      onClick={() => {
        if (mapMode !== "overlap") {
          switchMapMode("overlap");
          return;
        }
        setShowOverlap((s) => !s);
        if (showOverlap) {
          setShownFinding(null);
          onActiveContextChange?.(null);
        }
      }}
      title={`${showOverlap ? "Close" : "Open"} the overlap findings from the last findings scan`}
      style={showOverlap ? { borderColor: "#f59e0b", color: "#f59e0b", background: "rgba(245,158,11,0.07)" } : {}}
      type="button"
    >
      Overlap
    </button>
  );

  const pathControl = (
    <button
      className={`map-path-btn${pathMode ? " map-path-active" : ""}`}
      onClick={() => {
        if (mapMode !== "trace") {
          switchMapMode("trace");
          return;
        }
        setPathMode((p) => !p);
      }}
      title={
        viewMode === "full"
          ? "Trace the shortest route through visible Evidence links"
          : "Trace the shortest route through the summary graph"
      }
      type="button"
    >
      {pathMode
        ? pathSource
          ? "Pick Target"
          : "Pick Source"
        : "Start Trace"}
    </button>
  );

  return (
    <div className="map-pane">
      {/* ── Toolbar ── */}
      <div className="map-toolbar">
        <div className="map-toolbar-main">
          <div className="map-breadcrumb">
            <button
              className={`map-crumb-btn${breadcrumb.length === 0 ? " map-crumb-active" : ""}`}
              onClick={() => fetchSummary()}
              type="button"
            >
              Workspace
            </button>
            {breadcrumb.map((crumb, i) => (
              <span key={i} className="map-crumb-segment">
                <span className="map-crumb-sep">›</span>
                <span className="map-crumb-label">{crumb}</span>
              </span>
            ))}
            {summary && !loading && (
              <span className={`map-meta-pill${summaryExceedsEvidenceCap ? " map-meta-pill-warn" : ""}`}>
                {summary.nodes.length}&thinsp;groups&thinsp;·&thinsp;
                {summaryVisibleNodeCount.toLocaleString()}&thinsp;/&thinsp;{FULL_GRAPH_NODE_LIMIT.toLocaleString()}&thinsp;Evidence cap
                {hiddenLowSignalCount ? <>&thinsp;·&thinsp;{hiddenLowSignalCount.toLocaleString()}&thinsp;hidden</> : null}
                {fullGraph?.knowledge_only && knowledgeHiddenCount ? <>&thinsp;·&thinsp;{knowledgeHiddenCount.toLocaleString()}&thinsp;held by lens</> : null}
                {excludedFromScopeCount ? <>&thinsp;·&thinsp;{excludedFromScopeCount.toLocaleString()}&thinsp;excluded</> : null}
              </span>
            )}
            {viewMode === "full" && fullGraph && (
              <span className="map-meta-pill map-evidence-scope">
                Evidence: {evidenceScopeText(evidenceScope)}&thinsp;·&thinsp;{fullGraph.node_count.toLocaleString()}&thinsp;nodes
                {fullGraph.truncated ? <>&thinsp;(nearest first; more links not shown)</> : null}
                {evidenceScope.kind !== "all" && !summaryExceedsEvidenceCap && (
                  <button type="button" className="map-evidence-scope-btn" onClick={() => openEvidence(ALL_EVIDENCE)}>
                    Whole scope
                  </button>
                )}
              </span>
            )}
          </div>

          <div className="map-mode-switch" aria-label="Map mode">
            {MAP_MODES.map((mode) => (
              <button
                key={mode.id}
                className={`map-mode-tab${mapMode === mode.id ? " map-mode-tab-active" : ""}`}
                onClick={() => switchMapMode(mode.id)}
                data-tooltip={mode.tooltip}
                aria-label={`${mode.label}: ${mode.tooltip}`}
                title={mode.tooltip}
                type="button"
              >
                <span className="map-mode-tab-label">{mode.label}</span>
                <span className="map-mode-tab-sub">{mode.subLabel}</span>
              </button>
            ))}
          </div>
        </div>

        <div className="map-mode-controls">
          <div className="map-mode-copy">
            <span className="map-mode-label">{activeMapMode.label}</span>
            <span className="map-mode-hint">{activeMapMode.hint}</span>
          </div>

          <div className="map-toolbar-right map-toolbar-all" aria-label="Map controls">
            <MapSearch
              onPick={(result) => openEvidence({ kind: "neighbourhood", nodeId: result.id, label: result.label }, result.id)}
            />
            {viewModeControls}
            {typeFilterControls}
            {sourceSelector}
            {knowledgeControl}
            {signalControls}
            {edgeLayerControls}
            {pathControl}
            {overlapControl}
          </div>

          <button
            className="map-fit-btn"
            onClick={handleFit}
            title="Fit to viewport"
            type="button"
          >
            ⊡
          </button>
        </div>
      </div>

      {/* ── Body ── */}
      <div className="map-body">
        {/* Canvas */}
        <div className="map-canvas-wrap">
          <div className="map-canvas" ref={containerRef} />

          {!loading && !error && viewMode === "summary" && summary?.level === "top" && summary.total_nodes === 0 && (
            <div className="map-overlay map-scope-empty">
              {summary.hidden_node_count ? <>
                <span className="map-empty-title">This overview has no high-priority items.</span>
                <span className="map-overlay-sub">{summary.hidden_node_count.toLocaleString()} items are available in the supporting evidence view.</span>
                <button type="button" className="settings-upload-btn" onClick={() => setSupportingItems(true)}>Show supporting items</button>
              </> : <>
                <span className="map-empty-title">No items match the current selection.</span>
                <button type="button" className="settings-upload-btn" onClick={onNavigateScope}>Review workspace folders</button>
              </>}
            </div>
          )}

          {focusNotice && (
            <div className={`map-focus-notice${focusNotice.tone === "warn" ? " map-focus-notice-warn" : ""}`}>
              {focusNotice.text}
            </div>
          )}

          {!focusNotice && summaryExceedsEvidenceCap && viewMode !== "full" && (
            <div className="map-focus-notice map-focus-notice-warn">
              This generated selection has {summaryVisibleNodeCount.toLocaleString()} visible nodes, more than Evidence draws at once ({FULL_GRAPH_NODE_LIMIT.toLocaleString()}). Select a group and choose Open in Evidence, or find a file or symbol.
            </div>
          )}

          {mapWorkPending && (
            <div className="map-overlay">
              <WorkingStatus
                label={mapWorkLabel}
                detail={mapWorkDetail}
              />
            </div>
          )}

          {error && !loading && (
            <div className="map-overlay map-overlay-error">
              <span className="map-overlay-icon">⚠</span>
              <span>{error}</span>
              <button className="map-retry-btn" onClick={() => fetchSummary()}>
                Retry
              </button>
            </div>
          )}

          {pathMode && !pathNoRoute && (
            <div className="map-path-hint">
              {pathSource
                ? `● Click a target node to trace ${traceLayerText}`
                : `○ Click a source node to begin ${traceLayerText} trace`}
            </div>
          )}

          {pathNoRoute && (
            <div className="map-path-hint map-path-hint-warn">
              No direct path found between those nodes
            </div>
          )}
        </div>

        {/* Overlap findings panel */}
        {showOverlap && (
          <MapOverlapPanel
            only={layerSelection}
            onClearOnly={() => setLayerSelection(null)}
            focusFingerprint={focusFingerprint}
            shownFingerprint={shownFinding?.fingerprint ?? null}
            onShow={(finding) => {
              const hide = shownFinding?.fingerprint === finding.fingerprint;
              setShownFinding(hide ? null : finding);
              onActiveContextChange?.(hide ? null : {
                kind: "overlap-finding",
                source: "map",
                fingerprint: finding.fingerprint,
                method: finding.method,
                detail: finding.detail,
                locations: finding.locations.map((location) => location.handle),
                action: finding.action,
              });
            }}
            onClose={() => {
              setShowOverlap(false);
              setLayerSelection(null);
              setShownFinding(null);
              setFocusFingerprint(null);
              onActiveContextChange?.(null);
            }}
          />
        )}

        {/* Full-graph inspect panel */}
        {inspected && viewMode === "full" && !showOverlap && (
          <aside className="map-panel">
            <div className="map-panel-head">
              <span className="map-panel-name">{inspected.label}</span>
              <button className="map-panel-close" onClick={() => { setSelectedFull(null); onActiveContextChange?.(null); }} aria-label="Close">✕</button>
            </div>
            <div className="map-panel-section">
              <span className={`map-type-badge map-type-${inspected.type}`}>{inspected.type}</span>
              <span
                className="map-type-badge"
                style={{ color: clusterColor(inspected.cluster), borderColor: clusterColor(inspected.cluster) }}
              >
                {inspected.cluster}
              </span>
              <span
                className={`map-type-badge map-signal-badge map-signal-${inspected.signal_tier ?? "evidence"}`}
                title={inspected.signal_reason || "Signal tier"}
              >
                {signalTierLabel(inspected.signal_tier)}
              </span>
              <span
                className={`map-type-badge map-importance-badge map-importance-${inspected.importance_tier ?? "evidence"}`}
                title={inspected.importance_reason || "File importance"}
              >
                {importanceTierLabel(inspected.importance_tier)}
              </span>
              <DecisionBadge classification={inspected.decision_overlay?.decision_classification || inspected.decision_classification} />
            </div>

            <div className="map-inspector-block">
              <div className="map-inspector-title">What this appears to do</div>
              <p className="map-inspector-purpose">
                {inspected.purpose || (nodeDetail ? `${inspected.label} is a ${inspected.type} node. Source detail is limited for this item.` : "Loading source detail…")}
              </p>
            </div>

            <DecisionContextBlock overlay={inspected.decision_overlay} />

            <div className="map-provenance-grid">
              <div className="map-provenance-row">
                <span>Repo</span>
                <strong>{presentValue(inspected.repo || inspected.source_root_name)}</strong>
              </div>
              <div className="map-provenance-row">
                <span>Container</span>
                <strong>{presentValue(inspected.container || inspected.cluster)}</strong>
              </div>
              <div className="map-provenance-row map-provenance-wide">
                <span>Path</span>
                <strong>{presentValue(inspected.relative_path || inspected.source_file)}</strong>
              </div>
              <div className="map-provenance-row">
                <span>Location</span>
                <strong>{presentValue(inspected.source_location)}</strong>
              </div>
              <div className="map-provenance-row">
                <span>Symbol</span>
                <strong>{presentValue(inspected.symbol || inspected.label)}</strong>
              </div>
              <div className="map-provenance-row">
                <span>Kind</span>
                <strong>{presentValue(inspected.metadata?.kind || inspected.type)}</strong>
              </div>
              <div className="map-provenance-row">
                <span>Language</span>
                <strong>{presentValue(inspected.metadata?.language)}</strong>
              </div>
              <div className="map-provenance-row">
                <span>Origin</span>
                <strong>{presentValue(inspected.origin)}</strong>
              </div>
              <div className="map-provenance-row">
                <span>Signal</span>
                <strong>{presentValue(inspected.signal_reason)}</strong>
              </div>
              <div className="map-provenance-row">
                <span>Importance</span>
                <strong>{presentValue(inspected.importance_reason)}</strong>
              </div>
              <div className="map-provenance-row map-provenance-wide">
                <span>Source root</span>
                <strong>{presentValue(inspected.source_root)}</strong>
              </div>
              <div className="map-provenance-row map-provenance-wide">
                <span>Node id</span>
                <strong>{inspected.id}</strong>
              </div>
            </div>

            {metadataEntries(inspected).length > 0 && (
              <div className="map-inspector-block">
                <div className="map-inspector-title">Extra metadata</div>
                <div className="map-metadata-list">
                  {metadataEntries(inspected).map(([key, value]) => (
                    <div className="map-metadata-row" key={key}>
                      <span>{prettyMetadataKey(key)}</span>
                      <strong>{prettyMetadataValue(value)}</strong>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="map-inspector-block">
              <div className="map-inspector-title">Source excerpt</div>
              {inspected.source_excerpt?.lines?.length ? (
                <pre className="map-source-excerpt">
                  {inspected.source_excerpt.lines.map((line, idx) => {
                    const lineNumber = (inspected.source_excerpt?.start_line ?? 1) + idx;
                    return `${String(lineNumber).padStart(4, " ")}  ${line}`;
                  }).join("\n")}
                </pre>
              ) : (
                <div className="map-provenance-empty">
                  {inspected.source_excerpt?.unavailable_reason || (nodeDetail ? "No source excerpt available for this node." : "Loading…")}
                </div>
              )}
            </div>

            <div className="map-panel-actions">
              {evidenceScope.kind === "neighbourhood" && evidenceScope.nodeId === inspected.id ? (
                (evidenceScope.depth ?? 1) === 1 && (
                  <button
                    className="map-action-btn"
                    onClick={() => openEvidence({ ...evidenceScope, depth: 2 }, inspected.id)}
                  >
                    Expand to two steps
                  </button>
                )
              ) : (
                <button
                  className="map-action-btn"
                  onClick={() => openEvidence({ kind: "neighbourhood", nodeId: inspected.id, label: inspected.label }, inspected.id)}
                >
                  Show neighbourhood
                </button>
              )}
              <button
                className="map-action-btn"
                onClick={() => startPathFrom(inspected.id)}
              >
                Trace path from here
              </button>
            </div>

            {inspected.source_file && (
              <div className="map-inspector-footnote">
                Graph source: {inspected.source_file}
              </div>
            )}
          </aside>
        )}

        {selected && viewMode === "summary" && (
          <aside className="map-panel">
            <div className="map-panel-head">
              <span className="map-panel-name">{selected.label}</span>
              <button
                className="map-panel-close"
                onClick={() => { setSelected(null); onActiveContextChange?.(null); }}
                aria-label="Close panel"
              >
                ✕
              </button>
            </div>

            <div className="map-panel-section">
              <span
                className={`map-type-badge map-type-${selected.dominant_type}`}
              >
                {selected.dominant_type}
              </span>
              <span className="map-type-badge map-group-badge">
                {selected.group_type === "repo" ? "Repo / Project" : selected.group_type === "module" ? "Module" : "Group"}
              </span>
              {godNodeIds.has(selected.id) && (
                <span className="map-god-badge" title={`High-traffic node (${godNodeEdgeCounts[selected.id] ?? 0} edge weight)`}>
                  ⚡ High-traffic node ({godNodeEdgeCounts[selected.id] ?? 0} edges)
                </span>
              )}
              {selected.is_gap && (
                <span className="map-gap-badge" title="No visible physical links connect this group to the current map.">
                  Gap
                </span>
              )}
              <DecisionBadge classification={selected.decision_overlay?.decision_classification || selected.decision_classification || decisions[selected.id]} />
            </div>

            <div className="map-panel-stats">
              <div className="map-stat">
                <span className="map-stat-label">Total</span>
                <span className="map-stat-value">
                  {selected.node_count.toLocaleString()}
                </span>
              </div>
              <div className="map-stat">
                <span className="map-stat-label">Code</span>
                <span className="map-stat-value">
                  {selected.code_count.toLocaleString()}
                </span>
              </div>
              <div className="map-stat">
                <span className="map-stat-label">Docs</span>
                <span className="map-stat-value">
                  {selected.doc_count.toLocaleString()}
                </span>
              </div>
              <div className="map-stat">
                <span className="map-stat-label">Code %</span>
                <span className="map-stat-value">{pctCode}%</span>
              </div>
              <div className="map-stat">
                <span className="map-stat-label">Links</span>
                <span className="map-stat-value">{selected.connection_count ?? 0}</span>
              </div>
              <div className="map-stat">
                <span className="map-stat-label">Weight</span>
                <span className="map-stat-value">{selected.connection_weight ?? 0}</span>
              </div>
            </div>

            <div className="map-panel-bar-wrap">
              <div className="map-panel-bar">
                <div
                  className="map-panel-bar-fill"
                  style={{ width: `${pctCode}%` }}
                />
              </div>
              <div className="map-panel-bar-labels">
                <span>Code</span>
                <span>Docs</span>
              </div>
            </div>

            <DecisionContextBlock overlay={selected.decision_overlay} />

            {selected.is_gap && (
              <div className="map-gap-triage">
                <div className="map-gap-triage-head">
                  <span>Gap Triage</span>
                  <strong>{gapTypeLabel(selected.gap_type)}</strong>
                </div>
                <p>{selected.gap_detail || selected.gap_reason || "No visible group-to-group physical links at the current filters."}</p>
                {(selected.gap_evidence ?? []).length > 0 && (
                  <div className="map-gap-evidence">
                    {selected.gap_evidence?.map((item) => (
                      <span key={item}>{item}</span>
                    ))}
                  </div>
                )}
                <div className="map-gap-actions">
                  {selected.is_drillable && (
                    <button
                      className="map-action-btn map-action-primary"
                      onClick={() => handleDrillDown(selected)}
                    >
                      Drill In
                    </button>
                  )}
                  {selected.gap_actions?.includes("show_low_signal") && (
                    <button
                      className="map-action-btn"
                      onClick={() => {
                        setShowLowSignal(true);
                        openEvidence({ kind: "group", project: summary?.project ?? null, group: selected.id, label: selected.label });
                        setFocusNotice({ tone: "info", text: `Opening ${selected.label} in Evidence with low-signal nodes included.` });
                      }}
                    >
                      Show Low Signal
                    </button>
                  )}
                  <button
                    className="map-action-btn"
                    onClick={() => copyGapAskPrompt(selected)}
                  >
                    Copy Ask Prompt
                  </button>
                  <button
                    className="map-action-btn"
                    disabled={savingGapDecision !== null}
                    onClick={() => saveGapDecision(selected, "monitor")}
                  >
                    {savingGapDecision === "monitor" ? "Saving..." : "Mark Monitor"}
                  </button>
                  <button
                    className="map-action-btn"
                    disabled={savingGapDecision !== null}
                    onClick={() => saveGapDecision(selected, "archive")}
                  >
                    {savingGapDecision === "archive" ? "Saving..." : "Mark Archive"}
                  </button>
                </div>
              </div>
            )}

            <div className="map-relationships">
              <div className="map-relationships-head">
                <span>Connected Groups</span>
                <strong>{selectedConnections.length}</strong>
              </div>
              {selectedConnections.length > 0 ? (
                <div className="map-relationship-list">
                  {selectedConnections.map((connection) => (
                    <button
                      className="map-relationship-row"
                      key={connection.id}
                      onClick={() => focusSummaryGroup(connection.id)}
                    >
                      <span className="map-relationship-main">
                        <span className="map-relationship-label">{connection.label}</span>
                        <span className="map-relationship-relations">{relationList(connection.relations)}</span>
                      </span>
                      <span className="map-relationship-weight">{connection.weight}</span>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="map-relationship-empty">
                  {selected.gap_reason || "No visible group-to-group physical links at the current filters."}
                </div>
              )}
            </div>

            <div className="map-panel-actions">
              {selected.is_drillable && (
                <button
                  className="map-action-btn map-action-primary"
                  onClick={() => handleDrillDown(selected)}
                >
                  Explore {selected.label}&thinsp;→
                </button>
              )}
              <button
                className="map-action-btn"
                disabled={selected.node_count > FULL_GRAPH_NODE_LIMIT}
                title={selected.node_count > FULL_GRAPH_NODE_LIMIT ? "Too many nodes for one Evidence view: explore the group first." : undefined}
                onClick={() => openEvidence({ kind: "group", project: summary?.project ?? null, group: selected.id, label: selected.label })}
              >
                Open in Evidence
              </button>
              <button
                className="map-action-btn"
                onClick={() => startPathFrom(selected.id)}
              >
                Trace path from here
              </button>
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}

import type { Core } from "cytoscape";
import { apiErrorMessage, apiFetch } from "../api/client";
import { methodLabel } from "../domain/findings";

// Lines and ghost nodes drawn over the Map's canvas, on top of whatever view is loaded:
// - one overlap finding: lines between its files (or groups), as thick as its score;
// - the Overview overlap layer: lines between groups, as heavy as their shared findings;
// - outside work: a dashed line to a ghost node for something not on the map (or not in view).
// The canvas is rebuilt for every view, so the overlay is redrawn after each render.

export interface GhostNode {
  id: string;
  label: string;
  handle?: string;  // repo:path, opened on the Map when the ghost is tapped
  repo: string;
  onMap: boolean;  // on the map but not in this view (true), or in a repository not on the map
}

export interface MapLine {
  id: string;
  source: string;
  target: string;
  width: number;
  opacity: number;
  label: string;
  fingerprints?: string[];
  title?: string;
}

export interface InsideRing {
  node: string;
  width: number;
  title: string;
}

export interface MapOverlay {
  ghosts: GhostNode[];
  lines: MapLine[];
  rings: InsideRing[];
  fitTo?: string[];  // node ids (and the ghosts) to bring into view once drawn; empty fits everything
}

export const EMPTY_OVERLAY: MapOverlay = { ghosts: [], lines: [], rings: [] };

/** How much a finding overlaps, in words: its score means different things per method. */
export function scoreText(method: string, score: number): string {
  if (method === "exact_file" || method === "exact_section") return "exact copy";
  if (method === "semantic") return `${score.toFixed(2)} similar meaning`;
  return `${Math.round(score * 100)}% shared`;
}

/** A line for a share from 0 to 1: thin and faint for a small share, thick and solid for a copy. */
export function shareStyle(share: number): { width: number; opacity: number } {
  const clamped = Math.max(0, Math.min(1, share));
  return { width: 1.5 + 6.5 * clamped, opacity: 0.35 + 0.6 * clamped };
}

// ── The Overview overlap layer (GET /graph/overlap-layer) ──

interface LayerTally {
  count: number;
  weight: number;
  methods: Record<string, number>;
  fingerprints: string[];
}

export interface OverlapLayer {
  status: "ok" | "not_indexed";
  reason: string | null;
  lines: Array<LayerTally & { source: string; target: string }>;
  inside: Record<string, LayerTally>;
  ghosts: Array<{ id: string; label: string }>;
  shown_findings: number;
}

export async function loadOverlapLayer(project: string | null): Promise<OverlapLayer> {
  const res = await apiFetch(`/graph/overlap-layer${project ? `?project=${encodeURIComponent(project)}` : ""}`);
  if (!res.ok) throw new Error(await apiErrorMessage(res));
  return res.json();
}

function methodsText(methods: Record<string, number>): string {
  return Object.entries(methods).map(([method, n]) => `${n} ${methodLabel(method).toLowerCase()}`).join(", ");
}

export function layerOverlay(layer: OverlapLayer, groupLabel: (id: string) => string): MapOverlay {
  const heaviest = Math.max(0, ...layer.lines.map((line) => line.weight), ...Object.values(layer.inside).map((t) => t.weight));
  const share = (weight: number) => (heaviest ? weight / heaviest : 0);
  return {
    ghosts: layer.ghosts.map((ghost) => ({ id: ghost.id, label: ghost.label, repo: ghost.label, onMap: false })),
    lines: layer.lines.map((line) => ({
      id: `overlap-layer:${line.source}::${line.target}`,
      source: line.source,
      target: line.target,
      ...shareStyle(share(line.weight)),
      label: String(line.count),
      fingerprints: line.fingerprints,
      title: `${groupLabel(line.source)} ↔ ${groupLabel(line.target)}: ${line.count} finding${line.count === 1 ? "" : "s"} (${methodsText(line.methods)})`,
    })),
    rings: Object.entries(layer.inside).map(([node, tally]) => ({
      node,
      width: 2 + 7 * share(tally.weight),
      title: `${tally.count} finding${tally.count === 1 ? "" : "s"} inside ${groupLabel(node)}`,
    })),
  };
}

// ── Drawing ──

const OVERLAY = "map-overlay";

function ghostLabel(ghost: GhostNode): string {
  if (ghost.onMap) return `${ghost.label}\n(not in this view)`;
  if (ghost.label === ghost.repo) return `${ghost.repo}\n(not on this map)`;
  return `${ghost.label}\n(${ghost.repo}, not on this map)`;
}

export function drawOverlay(cy: Core, overlay: MapOverlay): void {
  cy.batch(() => {
    cy.elements(`.${OVERLAY}`).remove();
    cy.nodes(".overlap-inside").removeClass("overlap-inside");
    if (!overlay.ghosts.length && !overlay.lines.length && !overlay.rings.length) return;

    // Ghosts stand in a column beside the nodes they join (or the whole graph, when none are named),
    // so a wide Evidence view does not push them out of sight.
    const anchors = cy.collection();
    for (const id of overlay.fitTo ?? []) anchors.merge(cy.getElementById(id));
    const anchored = anchors.nonempty();
    const bb = (anchored ? anchors : cy.elements()).boundingBox();
    const step = anchored ? 70 : Math.max(70, Math.min(140, bb.h / Math.max(1, overlay.ghosts.length)));
    const top = anchored ? (bb.y1 + bb.y2) / 2 - (step * (overlay.ghosts.length - 1)) / 2 : bb.y1 + step / 2;
    const left = bb.x2 + (anchored ? 220 : 260);
    overlay.ghosts.forEach((ghost, index) => {
      cy.add({
        group: "nodes",
        data: {
          id: ghost.id,
          label: ghostLabel(ghost),
          handle: ghost.handle ?? "",
          repo: ghost.repo,
          onMap: ghost.onMap,
          size: 26,
          color: "#8a94b0",
        },
        classes: `${OVERLAY} map-ghost`,
        position: { x: left, y: top + step * index },
        grabbable: true,
      });
    });

    for (const line of overlay.lines) {
      if (cy.getElementById(line.source).empty() || cy.getElementById(line.target).empty()) continue;
      const dashed = line.source.startsWith("ghost:") || line.target.startsWith("ghost:")
        || line.source.startsWith("outside:") || line.target.startsWith("outside:");
      cy.add({
        group: "edges",
        data: {
          id: line.id,
          source: line.source,
          target: line.target,
          edgeWidth: line.width,
          lineOpacity: line.opacity,
          lineLabel: line.label,
          title: line.title ?? line.label,
          fingerprints: line.fingerprints ?? [],
        },
        classes: `${OVERLAY} map-line${dashed ? " map-line-outside" : ""}`,
      });
    }

    for (const ring of overlay.rings) {
      const node = cy.getElementById(ring.node);
      if (node.nonempty()) node.data("insideRing", ring.width).data("insideTitle", ring.title).addClass("overlap-inside");
    }
  });
  cy.resize();  // a side panel may have opened since the canvas was built; fit to its current size
  if (overlay.fitTo && !overlay.fitTo.length) {
    cy.fit(undefined, 60);  // the whole graph with its ghosts
  } else if (overlay.fitTo) {
    const targets = cy.collection();
    for (const id of overlay.fitTo) targets.merge(cy.getElementById(id));
    targets.merge(cy.nodes(".map-ghost"));
    if (targets.nonempty()) cy.fit(targets, 80);
  }
}

/** Styles appended to both Map style lists: they must come last to win. */
export const OVERLAY_STYLES: object[] = [
  {
    selector: "node.map-ghost",
    style: {
      shape: "round-rectangle",
      width: 26,
      height: 26,
      "background-color": "#0f1320",
      "background-opacity": 0.7,
      "border-width": 2,
      "border-style": "dashed",
      "border-color": "#8a94b0",
      label: "data(label)",
      color: "#a0aac4",
      "font-size": 11,
      "text-wrap": "wrap",
      "text-max-width": "180px",
      "text-valign": "bottom",
      "text-margin-y": 6,
    },
  },
  {
    selector: "edge.map-line",
    style: {
      width: "data(edgeWidth)",
      opacity: "data(lineOpacity)",
      "line-color": "#f59e0b",
      "curve-style": "bezier",
      "target-arrow-shape": "none",
      "source-arrow-shape": "none",
      label: "data(lineLabel)",
      "font-size": 10,
      color: "#f5c050",
      "text-background-color": "#0a0c14",
      "text-background-opacity": 0.85,
      "text-background-padding": "2px",
      "z-index": 30,
    },
  },
  { selector: "edge.map-line-outside", style: { "line-style": "dashed" } },
  { selector: "node.overlap-inside", style: { "border-width": "data(insideRing)", "border-color": "#f59e0b" } },
];

import catalog from "../../../examples/documents/document-evidence.example.json";

const sources = import.meta.glob<string>("../../../examples/documents/library/**/*.md", {
  eager: true, query: "?raw", import: "default",
});

export const trail = catalog.trails[0];
export type RecordNode = (typeof trail.nodes)[number];
export type Connection = (typeof trail.edges)[number];

const route = ["plan", "decision", "change", "feedRelease", "boardChange", "test", "release", "comparison", "copy"];
export const planTrace = route.slice(1).map((target, i) => {
  const edge = trail.edges.find(e => e.source === route[i] && e.target === target);
  if (!edge) throw new Error("Missing connection in the bundled Harbor plan trace");
  return edge;
});

export const checkoutComparison = trail.nodes.find(node => node.id === "comparison")!;

export function sourceText(node: RecordNode) {
  const path = node.document.slice("harbor:".length);
  return sources["../../../examples/documents/library/" + path];
}

export const statusLabels: Record<string, string> = {
  recorded: "Documented", older: "Older copy", proposed: "Proposed",
};

export function nodeStatus(id: string) {
  return trail.edges.find(edge => edge.target === id && edge.status !== "recorded")?.status ?? "recorded";
}

// Show the bundled sources only for the unmodified, fully listed fictional trail.
export function isHarborExample(data: { nodes: (Omit<RecordNode, "document"> & { document: string | null; listed: boolean; url: string | null })[]; edges: Connection[] }) {
  return data.nodes.length === trail.nodes.length && data.edges.length === trail.edges.length
    && trail.nodes.every(expected => data.nodes.some(node =>
      node.listed && !node.url && node.id === expected.id && node.title === expected.title
      && node.kind === expected.kind && node.document === expected.document && node.detail === expected.detail))
    && trail.edges.every(expected => data.edges.some(edge => edge.source === expected.source
      && edge.target === expected.target && edge.label === expected.label
      && edge.status === expected.status && edge.evidence === expected.evidence));
}

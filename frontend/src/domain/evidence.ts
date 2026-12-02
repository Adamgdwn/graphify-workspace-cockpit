import { apiErrorMessage, apiFetch } from "../api/client";

// The Map's Evidence view reads one scope of the workspace graph at a time
// (backend /graph/evidence): everything when the scope is small, one Overview
// group, or one node's neighbourhood. Search (/graph/search) finds a node to
// open; a node's excerpt and purpose come from /graph/node when it is opened.

export type EvidenceScope =
  | { kind: "all" }
  | { kind: "group"; project: string | null; group: string; label: string }
  | { kind: "neighbourhood"; nodeId: string; label: string; depth?: 1 | 2 };

export const ALL_EVIDENCE: EvidenceScope = { kind: "all" };

export interface EvidenceFlags {
  includeLowSignal: boolean;
  knowledgeOnly: boolean;
}

export interface SearchResult {
  id: string;
  label: string;
  type: string;
  repo: string;
  relative_path: string;
  source_location: string;
  signal_tier: string;
  exact: boolean;
}

export function evidenceScopeText(scope: EvidenceScope): string {
  if (scope.kind === "group") return `group ${scope.label}`;
  if (scope.kind === "neighbourhood") return `around ${scope.label}`;
  return "whole scope";
}

export function evidencePath(scope: EvidenceScope, flags: EvidenceFlags, maxNodes: number): string {
  const params = new URLSearchParams();
  if (scope.kind === "group") {
    params.set("group", scope.group);
    if (scope.project) params.set("project", scope.project);
  } else if (scope.kind === "neighbourhood") {
    params.set("node_id", scope.nodeId);
    params.set("depth", String(scope.depth ?? 1));
  }
  if (flags.includeLowSignal) params.set("include_low_signal", "true");
  if (flags.knowledgeOnly && !flags.includeLowSignal) params.set("knowledge_only", "true");
  params.set("max_nodes", String(maxNodes));
  return `/graph/evidence?${params.toString()}`;
}

export async function searchGraph(query: string, signal?: AbortSignal): Promise<SearchResult[]> {
  const res = await apiFetch(`/graph/search?q=${encodeURIComponent(query)}&limit=20`, { signal });
  if (!res.ok) throw new Error(await apiErrorMessage(res));
  const body = await res.json() as { results: SearchResult[] };
  return body.results;
}

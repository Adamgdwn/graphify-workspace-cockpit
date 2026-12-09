import { apiErrorMessage, apiFetch } from "../api/client";

// Overlaps and gaps from the lookup index's findings scan. The rules live
// server-side (backend/services/findings.py and semantic_findings.py); pages
// only filter and record review status, keyed by each finding's fingerprint.

export interface FindingLocation {
  repo: string;
  path: string;
  start_line: number | null;
  end_line: number | null;
  handle: string;
}

export interface Finding {
  fingerprint: string;
  method: string;
  score: number;
  action: string;
  detail: string;
  known: boolean;
  locations: FindingLocation[];
}

export interface CheckInfo {
  expectation: string;
  action: string;
  default: boolean;
}

export type CheckStatus = "pass" | "fail" | "skip" | "unknown";

export interface FindingsReport {
  status: "ok" | "not_indexed";
  reason: string | null;
  scan?: Record<string, string>;
  baseline_recorded_at?: string | null;
  overlaps?: Finding[];
  gaps?: Finding[];
  checks?: Record<string, Record<string, CheckStatus>>;
  repo_problems?: Record<string, string[]>;
  check_info: Record<string, CheckInfo>;
}

export interface TriageResult {
  verdict: "duplicate" | "reference" | "related" | "unknown";
  confidence: number;
  insight_kind?: string;
  actionability_score?: number;
  decision_impact?: string;
  reason: string;
  action: string;
  evidence_summary?: string;
  per_side_purpose?: { cluster_a?: string; cluster_b?: string };
  similarities?: string[];
  differences?: string[];
  canonicality_signals?: string[];
  open_questions?: string[];
  model: string;
}

export type ReviewStatus = "untriaged" | "triaged" | "task-created" | "dismissed";

export interface ReviewRecord {
  status: ReviewStatus;
  triage_result?: TriageResult;
  recommendation_id?: string;
  updated_at?: string;
}

export const REVIEW_STATUS_LABELS: Record<ReviewStatus, string> = {
  untriaged: "Untriaged",
  triaged: "Triaged",
  "task-created": "Task created",
  dismissed: "Dismissed",
};

const METHOD_LABELS: Record<string, string> = {
  exact_file: "Identical files",
  exact_section: "Identical sections",
  token_clone: "Copied code",
  near_duplicate: "Near-duplicate documents",
  semantic: "Similar meaning",
  folder_copy: "Folder copies",
  document_copy: "Documents with the same text",
  document_near: "Documents sharing most of their wording",
};

export function methodLabel(method: string): string {
  return METHOD_LABELS[method] ?? method.replace(/_/g, " ");
}

export function repoCount(finding: Finding): number {
  return new Set(finding.locations.map((l) => l.repo)).size;
}

export function reviewStatus(reviews: Record<string, ReviewRecord>, fingerprint: string): ReviewStatus {
  return reviews[fingerprint]?.status ?? "untriaged";
}

async function json<T>(response: Response): Promise<T> {
  if (!response.ok) throw new Error(await apiErrorMessage(response));
  return (await response.json()) as T;
}

export async function loadFindings(): Promise<FindingsReport> {
  return json<FindingsReport>(await apiFetch(`/api/findings`));
}

export async function loadReviews(): Promise<Record<string, ReviewRecord>> {
  const body = await json<{ pairs?: Record<string, ReviewRecord> }>(await apiFetch(`/overlap/status`));
  return body.pairs ?? {};
}

export async function saveReview(
  fingerprint: string,
  status: ReviewStatus,
  extras: { triage_result?: TriageResult; recommendation_id?: string } = {},
): Promise<ReviewRecord> {
  return json<ReviewRecord>(await apiFetch(`/overlap/status/${encodeURIComponent(fingerprint)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status, ...extras }),
  }));
}

export async function triageFinding(fingerprint: string): Promise<TriageResult> {
  return json<TriageResult>(await apiFetch(`/overlap/triage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fingerprint }),
  }));
}

export async function createFindingTask(fingerprint: string, triage?: TriageResult): Promise<{ id?: string }> {
  return json<{ id?: string }>(await apiFetch(`/recommendations/from-overlap`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fingerprint, ...(triage ? { triage_result: triage } : {}) }),
  }));
}

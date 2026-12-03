import { apiErrorMessage, apiFetch } from "../api/client";
import type { ReviewStatus } from "./findings";

// Copies of a project across folders, from the copy scan (`python -m backend.lookup copies scan`).
// The verdict, the next steps and the attribution are worked out server-side
// (backend/services/working_copy_report.py); pages show them and record the owner's review.
// The cockpit only reports: moving, merging and deleting copies stay with the owner.

export type CopyVerdict = "diverged" | "stale copies" | "in step";
export type CopyRole = "current" | "suggested" | "holds work" | "behind" | "in step" | "worktree" | "dismissed" | "release package" | "source tree";

export const SOURCE_PATH_LABELS = {
  only_here: "Only in this copy",
  newer_here: "Newer in this copy",
  only_in_keeper: "Only in the kept copy",
  newer_in_keeper: "Newer in the kept copy",
};

export interface OlderSide {
  files: string[];
  folders: { path: string; older_files: number }[];
}

export interface WorkingCopy {
  handle: string;
  mode: "full" | "metadata";
  kind: "git" | "project";
  worktree: boolean;
  in_verdict: boolean;
  branch: string | null;
  unpushed: number | null;
  uncommitted: number;
  release_package?: boolean;
  comparison_basis?: "files" | "commits" | null;
  file_age?: { here: OlderSide; in_reference: OlderSide; same_time: string[] } | null;
  uncommitted_examples?: string;
  source_paths?: Partial<Record<keyof typeof SOURCE_PATH_LABELS, string[]>>;
  newest_change: string | null;
  role: CopyRole;
  has: string; // work this copy has that the kept copy lacks
  lacks: string; // work the kept copy has that this copy lacks
  unconfirmed: number;
  who: string;
}

export interface CopyGroup {
  fingerprint: string;
  status: CopyVerdict;
  summary: string;
  computed_current: string | null;
  owner_current: string | null;
  keeper: string | null;
  review_status: ReviewStatus;
  recommendation_id: string | null;
  dismissed_copies: string[];
  copies: WorkingCopy[];
  next_steps: string[];
  needs_attention: boolean;
}

export interface WorkingCopiesReport {
  status: "ok" | "not_scanned";
  reason: string | null;
  scanned_at?: string | null;
  groups: CopyGroup[];
  attention?: number;
}

export interface CopyReviewPatch {
  status?: ReviewStatus;
  current_copy?: string | null;
  dismissed_copies?: string[];
  recommendation_id?: string;
}

export const ROLE_LABELS: Record<CopyRole, string> = {
  current: "Current",
  suggested: "Suggested to keep",
  "holds work": "Holds work",
  "release package": "Release package",
  "source tree": "Source tree",
  behind: "Behind",
  "in step": "In step",
  worktree: "Linked worktree",
  dismissed: "Kept on purpose",
};

export const VERDICT_LABELS: Record<CopyVerdict, string> = {
  diverged: "Diverged",
  "stale copies": "Stale copies",
  "in step": "In step",
};

async function json<T>(response: Response): Promise<T> {
  if (!response.ok) throw new Error(await apiErrorMessage(response));
  return (await response.json()) as T;
}

export async function loadWorkingCopies(): Promise<WorkingCopiesReport> {
  return json<WorkingCopiesReport>(await apiFetch(`/api/working-copies`));
}

export async function saveCopyReview(fingerprint: string, patch: CopyReviewPatch): Promise<void> {
  await json<unknown>(await apiFetch(`/api/working-copies/${encodeURIComponent(fingerprint)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  }));
}

export async function createCopyTask(fingerprint: string): Promise<{ id?: string }> {
  return json<{ id?: string }>(await apiFetch(`/recommendations/from-working-copy`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fingerprint }),
  }));
}

/** The copies needing the owner, diverged first: what the Command Center card counts. */
export function attentionGroups(report: WorkingCopiesReport | null): CopyGroup[] {
  return (report?.groups ?? []).filter((group) => group.needs_attention);
}

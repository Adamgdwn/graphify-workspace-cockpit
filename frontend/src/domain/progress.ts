import { apiErrorMessage, apiFetch } from "../api/client";

// The progress check (plan slice M8): GET /progress and POST /progress/checked, the same answer as
// `python -m backend.lookup progress [--mark]`. What is new and what is gone in the owner's work lists
// (clean-up, overlapping pairs, copy groups) since the last check.

export interface ProgressEntry { key: string; title: string; link: string | null; ignored: boolean; before?: number; now?: number }
export interface ProgressList {
  id: string; title: string; link: string | null; before: number | null; now: number;
  new: ProgressEntry[]; gone: ProgressEntry[]; changed: ProgressEntry[]; new_count: number; gone_count: number; note: string | null;
}
export interface ProgressCheck { at: string; counts: Record<string, number> }
export interface Progress {
  first: boolean; since: string | null; now: string; waste_checked_at: string | null;
  lists: ProgressList[]; totals: { new: number; gone: number; changed: number };
  decided_since: { clean_up?: number; overlaps?: number; copies?: number };
  notes: string[]; history: ProgressCheck[];
}

// The clean-up list's kinds, summed into one column in the history.
export const WASTE_LISTS = ["generated", "copies", "orphan_documents", "orphan_code", "uncalled"];

export async function loadProgress(refresh = false, signal?: AbortSignal): Promise<Progress> {
  const r = await apiFetch(`/progress${refresh ? "?refresh=true" : ""}`, { signal });
  if (!r.ok) throw new Error(await apiErrorMessage(r, "Could not compare with the last check"));
  return r.json();
}

export async function markChecked(): Promise<Progress> {
  const r = await apiFetch("/progress/checked", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh: false }),
  });
  if (!r.ok) throw new Error(await apiErrorMessage(r, "Could not keep this check"));
  return r.json();
}

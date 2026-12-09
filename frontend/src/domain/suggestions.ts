import { apiErrorMessage, apiFetch } from "../api/client";

// Suggestions with cost and benefit (plan slice M7): GET /suggestions, POST /suggestions/ask,
// PUT /suggestions/choice. The same answers as `python -m backend.lookup suggest` and `choose`.

export type Risk = "low" | "medium" | "high";
export interface SuggestionOption { id: string; label: string; cost: string; benefit: string; risk: Risk; from_rules?: boolean }
export interface KeptSuggestion {
  options: SuggestionOption[]; recommended: string | null; why: string; steps: string[]; check_first: string[];
  at: string; agent: string; model: string | null; seconds: number; current: boolean;
}
export interface Suggestion { key: string; title: string; options: SuggestionOption[]; kept: KeptSuggestion | null; choice: string | null; asked?: boolean }

/** A clean-up item by its key, or an overlap item by its pair and `area:NAME` / `file:PATH`. */
export type SuggestionRef = { waste: string } | { a: string; b: string; item: string };

function query(ref: SuggestionRef): string {
  return new URLSearchParams(ref as Record<string, string>).toString();
}

export async function loadSuggestion(ref: SuggestionRef, signal?: AbortSignal): Promise<Suggestion> {
  const r = await apiFetch(`/suggestions?${query(ref)}`, { signal });
  if (!r.ok) throw new Error(await apiErrorMessage(r, "Could not load the options"));
  return r.json();
}

export async function askSuggestion(ref: SuggestionRef, refresh: boolean): Promise<Suggestion> {
  const r = await apiFetch("/suggestions/ask", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...ref, refresh }),
  });
  if (!r.ok) throw new Error(await apiErrorMessage(r, "Could not ask for suggestions"));
  return r.json();
}

export async function saveWasteChoice(key: string, choice: string | null): Promise<void> {
  const r = await apiFetch("/suggestions/choice", {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ waste: key, choice }),
  });
  if (!r.ok) throw new Error(await apiErrorMessage(r, "Could not save the choice"));
}

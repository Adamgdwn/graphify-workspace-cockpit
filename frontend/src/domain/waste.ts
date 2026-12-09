import { apiErrorMessage, apiFetch } from "../api/client";

// The clean-up list (plan slice M6): GET /waste, the same answer as `python -m backend.lookup waste`.

export type Sure = "sure" | "likely" | "worth a look";
export type KindId = "generated" | "copies" | "orphan_documents" | "orphan_code" | "uncalled";

export interface WasteItem {
  kind: KindId; project: string; path: string; what: string; reason: string; sure: Sure;
  line?: number; changed?: string; size?: number; files?: number; examples?: string[]; holds_work: boolean; link?: string;
  key: string; choice?: string; choice_label?: string; suggested?: string; suggested_label?: string;  // M7
}
export interface WasteKind {
  kind: KindId; title: string; count: number; items: WasteItem[]; more: number; notes: string[]; sure: Partial<Record<Sure, number>>;
  ignored: number; ignored_items: WasteItem[];
}
export interface WasteList {
  projects: { name: string; path: string; indexed: boolean; index_built: string | null }[];
  plain: string[]; kinds: WasteKind[]; total: number; ignored: number; not_read: number; checked_at: string; seconds: number;
}

export async function loadWaste(refresh = false, signal?: AbortSignal): Promise<WasteList> {
  const r = await apiFetch(`/waste${refresh ? "?refresh=true" : ""}`, { signal });
  if (!r.ok) throw new Error(await apiErrorMessage(r, "Could not check the chosen folders"));
  return r.json();
}


// What a running map rebuild is on (/graph/rebuild/status "progress"), in words.
export type RebuildProgress = {
  phase: "map" | "index" | "copies";
  folder: string | null;
  number: number | null;
  total: number | null;
};

export function rebuildProgressText(progress: RebuildProgress | null | undefined): string | null {
  if (!progress) return null;
  const which = progress.folder ? `${progress.folder} (${progress.number} of ${progress.total})` : "";
  if (progress.phase === "map") return `Step 1 of 3: reading ${which}…`;
  if (progress.phase === "index") return `Step 2 of 3: updating the lookup for ${which}…`;
  return "Step 3 of 3: comparing files for copies…";
}

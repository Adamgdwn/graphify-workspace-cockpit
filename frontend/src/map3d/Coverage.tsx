// What the map covers (plan: "The map as a working tool", slice R1). The server decides which chosen
// folders are on the map and which were compared for copies; this file only says so. A folder that was
// not compared must never read as a folder with no overlap.

export type CoverageFolder = {
  path: string;
  name: string;
  mapped: boolean;
  /** Why it is not on the map, or has no point in this view. */
  reason: string | null;
  copies: "checked" | "partly" | "not_checked";
  copies_reason: string | null;
  /** Files read by the copy check; null when an older check did not record it. */
  files_compared: number | null;
};

export type Coverage = {
  /** False for a map made before skipped folders were recorded. */
  recorded: boolean;
  folders: CoverageFolder[];
  mapped: number;
  checked: number;
  checked_at: string | null;
  note: string | null;
};

/** Map drawing colour for a folder not compared for copies: drawn as an outline in this grey. */
export const UNCHECKED_COLOR = "#8a9ba5";

export function coverageOf(coverage: Coverage | null | undefined, folder: string | null): CoverageFolder | null {
  return (folder && coverage?.folders.find((f) => f.path === folder)) || null;
}

export function isUnchecked(coverage: Coverage | null | undefined, folder: string | null): boolean {
  return coverageOf(coverage, folder)?.copies === "not_checked";
}

function dayAndTime(iso: string): string {
  const when = new Date(iso);
  return Number.isNaN(when.getTime()) ? iso : when.toLocaleString([], { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

function checkedText(coverage: Coverage): string {
  const total = coverage.folders.length;
  if (!coverage.checked_at) return "not checked for copies";
  const partly = coverage.folders.filter((f) => f.copies === "partly").length;
  return `copies checked in ${coverage.checked} of ${total}${partly ? ` (${partly} more in part)` : ""}, ${dayAndTime(coverage.checked_at)}`;
}

/** Folders with something to say: not on the map, no point in this view, or not fully compared. */
function gaps(coverage: Coverage): CoverageFolder[] {
  return coverage.folders.filter((f) => f.reason || f.copies !== "checked");
}

/** The one line under the scope name. */
export function CoverageLine({ coverage, onOpen }: { coverage: Coverage; onOpen: () => void }) {
  const missing = gaps(coverage).length;
  return (
    <p className="map3d-coverage">
      {coverage.mapped} of {coverage.folders.length} chosen folders mapped · {checkedText(coverage)}
      {missing > 0 && <> · <button type="button" className="map3d-linkbutton" onClick={onOpen}>{missing} with gaps</button></>}
    </p>
  );
}

function gapText(folder: CoverageFolder): string[] {
  const lines = [];
  if (!folder.mapped) lines.push(`Not on the map: ${folder.reason}.`);
  else if (folder.reason) lines.push(`No point in this view: ${folder.reason}.`);
  if (folder.copies === "partly") lines.push(`Partly checked for copies: ${folder.copies_reason}.`);
  if (folder.copies === "not_checked") {
    lines.push(folder.copies_reason === folder.reason ? "Not checked for copies either." : `Not checked for copies: ${folder.copies_reason}.`);
  }
  return lines;
}

/** Every chosen folder with a gap, and why. */
export function CoveragePanel({ coverage }: { coverage: Coverage }) {
  const missing = gaps(coverage);
  return (
    <>
      <h2>What this map covers</h2>
      <p className="map3d-sub">{coverage.mapped} of {coverage.folders.length} chosen folders mapped · {checkedText(coverage)}</p>
      {coverage.note && <p className="gf-message" data-tone="warn">{coverage.note}</p>}
      {missing.length === 0 && <p className="map3d-text">Every chosen folder is on the map and was compared for copies.</p>}
      <ul className="map3d-rows">
        {missing.map((folder) => (
          <li key={folder.path}>
            <strong title={folder.path}>{folder.name}</strong>
            {gapText(folder).map((line) => <span key={line} className="map3d-sentence">{line}</span>)}
          </li>
        ))}
      </ul>
      <p><a className="example-map-link" href="#scope">Refresh the map on Scope →</a></p>
    </>
  );
}

/** Said in a folder's panel in place of its shared files, or beside them when it was compared in part. */
export function CoverageNote({ folder }: { folder: CoverageFolder | null }) {
  if (!folder || folder.copies === "checked") return null;
  return (
    <p className="map3d-text map3d-coverage-note">
      <strong>{folder.copies === "partly" ? "Partly checked for copies" : "Not checked for copies"}</strong>: {folder.copies_reason}.
      {folder.copies === "not_checked" ? " It may still share files with other folders." : ""}
    </p>
  );
}

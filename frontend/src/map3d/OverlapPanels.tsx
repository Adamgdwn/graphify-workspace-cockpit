// Shared files on the 3D map: the lookup index's overlap findings as lines between points
// (/map/overlaps). The server places every finding; these panels only say what a line or a point shares.

import { methodWords } from "./AboutPanels";
import { UNCHECKED_COLOR, type Coverage } from "./Coverage";

export type OverlapLine = { source: string; target: string; count: number; weight: number; methods: Record<string, number> };
export type MapOverlaps = {
  status: string;
  reason: string | null;
  lines: OverlapLine[];
  /** Findings with every copy inside one point. */
  inside: Record<string, { count: number; methods: Record<string, number> }>;
  /** Findings shared with indexed projects that are not on this map. */
  beyond: Record<string, { count: number; projects: { project: string; count: number }[] }>;
  coverage?: Coverage | null;
};

/** Map drawing colour for shared-file lines (the design guide's "needs a look" tone). */
export const OVERLAP_COLOR = "#ffbf75";

function count(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString()} ${n === 1 ? one : many}`;
}

export function kinds(methods: Record<string, number>): string {
  return Object.entries(methods)
    .sort((a, b) => b[1] - a[1])
    .map(([method, n]) => `${n.toLocaleString()} ${methodWords(method, n)}`)
    .join(", ");
}

export function findOverlapLine(data: MapOverlaps | null, a: string, b: string): OverlapLine | null {
  return data?.lines.find((l) => (l.source === a && l.target === b) || (l.source === b && l.target === a)) ?? null;
}

const REVIEW = <p><a className="example-map-link" href="#overlaps">Review them on Overlaps and gaps →</a></p>;

/** What one line shares. */
export function OverlapLineSection({ line, label }: { line: OverlapLine; label: (id: string) => string }) {
  return (
    <>
      <h3>Shared files</h3>
      <p className="map3d-text">
        <strong>{label(line.source)}</strong> and <strong>{label(line.target)}</strong> share {count(line.count, "overlap")}: {kinds(line.methods)}.
      </p>
      {REVIEW}
    </>
  );
}

/** What one point shares with the other points, inside itself and with projects not on the map. */
export function OverlapPointSection({ id, data, label, onLine }: {
  id: string;
  data: MapOverlaps;
  label: (id: string) => string;
  onLine: (source: string, target: string) => void;
}) {
  const lines = data.lines.filter((l) => l.source === id || l.target === id);
  const inside = data.inside[id];
  const beyond = data.beyond[id];
  if (!lines.length && !inside && !beyond) return null;
  return (
    <>
      <h3>Shared files</h3>
      {lines.length > 0 && (
        <ul className="map3d-list">
          {lines.map((l) => {
            const other = l.source === id ? l.target : l.source;
            return (
              <li key={other}>
                <button type="button" onClick={() => onLine(l.source, l.target)} title={kinds(l.methods)}>{label(other)}</button>
                <span>{count(l.count, "overlap")}</span>
              </li>
            );
          })}
        </ul>
      )}
      {inside && <p className="map3d-text">{count(inside.count, "overlap")} with every copy inside it: {kinds(inside.methods)}.</p>}
      {beyond && (
        <p className="map3d-text">
          {count(beyond.count, "overlap")} with projects not on this map, most with {beyond.projects.slice(0, 3).map((p) => `${p.project} (${p.count.toLocaleString()})`).join(", ")}.
        </p>
      )}
      {REVIEW}
    </>
  );
}

/** The lines on this level, most shared first. `unchecked` counts the folders shown that were not compared. */
export function OverlapSummary({ data, unchecked, label, onLine }: {
  data: MapOverlaps | null;
  unchecked: number;
  label: (id: string) => string;
  onLine: (source: string, target: string) => void;
}) {
  if (!data) return <p className="gf-help" role="status">Reading shared files…</p>;
  if (data.status !== "ok") return <p className="gf-help">Shared files are not known yet: {data.reason ?? "the lookup index has no overlap check."}</p>;
  const notCompared = unchecked > 0 && (
    <p className="gf-help">
      <i className="map3d-swatch is-outline" style={{ borderColor: UNCHECKED_COLOR }} aria-hidden="true" /> {count(unchecked, "outlined grey point")} {unchecked === 1 ? "was" : "were"} not
      checked for copies, so no line there does not mean no overlap.
    </p>
  );
  if (!data.lines.length) {
    return (
      <>
        <p className="gf-help">{unchecked ? "No files are shared between the points that were compared." : "No files are shared between these points."}</p>
        {notCompared}
      </>
    );
  }
  return (
    <>
      <p className="gf-help">
        <i className="map3d-swatch" style={{ background: OVERLAP_COLOR }} aria-hidden="true" /> Amber lines join points that share files.
        Click one to see what they share.
      </p>
      {notCompared}
      <ul className="map3d-list">
        {data.lines.slice(0, 12).map((l) => (
          <li key={`${l.source}|${l.target}`}>
            <button type="button" onClick={() => onLine(l.source, l.target)} title={kinds(l.methods)}>
              {label(l.source)} ↔ {label(l.target)}
            </button>
            <span>{count(l.count, "overlap")}</span>
          </li>
        ))}
      </ul>
      {data.lines.length > 12 && <p className="gf-help">Showing 12 of {data.lines.length.toLocaleString()} lines.</p>}
    </>
  );
}

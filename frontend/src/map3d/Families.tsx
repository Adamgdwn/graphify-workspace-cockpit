// Repeated code on the 3D map: files copied into the same set of projects (/map/families).
// The server groups the overlap findings and places every project and family hub; this file
// fetches that answer, turns it into scene points and lines, and says what a hub or project holds.
// "This is intended" marks a whole family's findings dismissed (/overlap/status/bulk); "Undo" puts
// back each finding's record as it was (/overlap/status/restore).

import { useCallback, useEffect, useState, type ReactNode } from "react";
import { apiFetch } from "../api/client";
import { OVERLAP_COLOR, kinds } from "./OverlapPanels";
import type { SceneLink, ScenePoint } from "./scene";

type Place = { project: string; path: string };
export type Family = {
  id: string;
  projects: string[];
  files: number;
  copies: number;
  extra_copies: number;
  methods: Record<string, number>;
  names: string[];
  folders: { folder: string; files: number }[];
  listed: { fingerprint: string; method: string; name: string; places: Place[] }[];
  fingerprints: string[];
  position: [number, number, number] | null;
};
export type FamilyProject = {
  id: string;
  name: string;
  folder: string | null;
  folder_label: string | null;
  families: number;
  inside: number;
  position: [number, number, number] | null;
};
export type Families = { status: string; reason: string | null; families: Family[]; projects: FamilyProject[]; left_off: number };
export type FamiliesState = "idle" | "loading" | "ready" | "error";
type Marked = { title: string; count: number; previous: Record<string, unknown> };

const PROJECT_COLOR = "#84eee4"; // the map's code colour: these points are projects
const FILES_SHOWN = 25;
const FAMILIES_SHOWN = 30;

function count(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString()} ${n === 1 ? one : many}`;
}

/** A family's short name: the folder its files sit in, or else its most common file name. */
export function familyTitle(family: Family): string {
  return family.folders[0]?.folder || family.names[0] || "Shared files";
}

/** The label on a family's hub: what it is and how many projects hold it. */
function hubLabel(family: Family): string {
  return `${familyTitle(family)} ×${family.projects.length}`;
}

/** Fetches the families when the view is first opened, and marks or unmarks a family. */
export function useFamilies(active: boolean) {
  const [data, setData] = useState<Families | null>(null);
  const [state, setState] = useState<FamiliesState>("idle");
  const [marked, setMarked] = useState<Marked | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    setState((s) => (s === "ready" ? s : "loading"));
    apiFetch("/map/families")
      .then(async (response) => {
        if (!response.ok) throw new Error(`${response.status}`);
        setData((await response.json()) as Families);
        setState("ready");
      })
      .catch((e: Error) => {
        setError(e.message);
        setState("error");
      });
  }, []);

  useEffect(() => {
    if (active && state === "idle") load();
  }, [active, state, load]);

  const post = useCallback(async (path: string, body: object) => {
    const response = await apiFetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!response.ok) throw new Error(`${response.status}`);
    const answer = await response.json();
    load();
    return answer;
  }, [load]);

  const markIntended = useCallback(async (family: Family) => {
    const answer = await post("/overlap/status/bulk", {
      keys: family.fingerprints, status: "dismissed", note: "intended: repeated code family on the map",
    }) as { updated: number; previous: Record<string, unknown> };
    setMarked({ title: familyTitle(family), count: answer.updated, previous: answer.previous });
  }, [post]);

  const undo = useCallback(async () => {
    if (!marked) return;
    await post("/overlap/status/restore", { previous: marked.previous });
    setMarked(null);
  }, [marked, post]);

  return { data, state, error, marked, markIntended, undo };
}

/** Scene points and lines: a hub per family, joined to every project holding a copy. */
export function familyScene(data: Families | null): { points: ScenePoint[]; links: SceneLink[] } {
  const points: ScenePoint[] = [];
  const links: SceneLink[] = [];
  if (!data) return { points, links };
  for (const project of data.projects) {
    if (!project.position) continue;
    points.push({
      id: project.id,
      label: project.name,
      position: project.position,
      radius: 0.034 + 0.014 * Math.log10(1 + project.families),
      color: PROJECT_COLOR,
    });
  }
  const drawn = new Set(points.map((p) => p.id));
  const most = Math.max(1, ...data.families.map((f) => f.files));
  for (const family of data.families) {
    if (!family.position) continue;
    points.push({
      id: family.id,
      label: hubLabel(family),
      position: family.position,
      radius: 0.022 + 0.018 * Math.log10(1 + family.extra_copies),
      color: OVERLAP_COLOR,
    });
    for (const name of family.projects) {
      const target = `project:${name}`;
      if (drawn.has(target)) {
        links.push({ source: family.id, target, strength: 0.4 + 0.6 * (Math.log1p(family.files) / Math.log1p(most)), color: OVERLAP_COLOR });
      }
    }
  }
  return { points, links };
}

function MarkedNotice({ marked, onUndo }: { marked: Marked | null; onUndo: () => void }) {
  if (!marked) return null;
  return (
    <p className="gf-message" data-tone="info" role="status">
      {marked.title}: {count(marked.count, "finding")} marked as intended.{" "}
      <button type="button" className="map3d-back" onClick={onUndo}>Undo</button>
    </p>
  );
}

const REVIEW = <p><a className="example-map-link" href="#overlaps">Review them on Overlaps and gaps →</a></p>;

/** Nothing picked: the families, most extra copies first. */
export function FamiliesOverview({ data, state, error, marked, onUndo, onPick }: {
  data: Families | null;
  state: FamiliesState;
  error: string;
  marked: Marked | null;
  onUndo: () => void;
  onPick: (id: string) => void;
}) {
  const [all, setAll] = useState(false);
  if (state === "loading" || state === "idle") return <p className="gf-help" role="status">Grouping shared files by project…</p>;
  if (state === "error" || !data) return <p className="gf-message" data-tone="danger">Repeated code could not be read: {error}</p>;
  if (data.status !== "ok") return <p className="gf-help">Shared files are not known yet: {data.reason ?? "the lookup index has no overlap check."}</p>;
  const files = data.families.reduce((n, f) => n + f.files, 0);
  const extra = data.families.reduce((n, f) => n + f.extra_copies, 0);
  const shown = all ? data.families : data.families.slice(0, FAMILIES_SHOWN);
  const inside = data.projects.filter((p) => p.inside > 0).sort((a, b) => b.inside - a.inside);
  return (
    <>
      <h2>Repeated code</h2>
      <MarkedNotice marked={marked} onUndo={onUndo} />
      <p className="gf-help">
        <i className="map3d-swatch" style={{ background: OVERLAP_COLOR }} aria-hidden="true" /> Each amber hub is a set of files
        copied into the same projects; its lines go to every project holding a copy. The most extra copies are first.
      </p>
      <p className="map3d-text">
        {count(data.families.length, "family", "families")} of shared files: {count(files, "file")} with {count(extra, "extra copy", "extra copies")}.
      </p>
      <ul className="map3d-list">
        {shown.map((family) => (
          <li key={family.id}>
            <button type="button" onClick={() => onPick(family.id)} title={family.names.join(", ")}>
              {familyTitle(family)} <span>{family.names.slice(0, 2).join(", ")}</span>
            </button>
            <span>{count(family.files, "file")} × {family.projects.length}</span>
          </li>
        ))}
      </ul>
      {data.families.length > FAMILIES_SHOWN && (
        <button type="button" className="map3d-back" onClick={() => setAll((v) => !v)}>
          {all ? "Show fewer" : `Show all ${data.families.length.toLocaleString()}`}
        </button>
      )}
      {inside.length > 0 && (
        <>
          <h3>Copies inside one project</h3>
          <ul className="map3d-list">
            {inside.slice(0, 12).map((p) => (
              <li key={p.id}>
                <span className="map3d-list-name">{p.name}</span>
                <span>{count(p.inside, "finding")}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {data.left_off > 0 && (
        <p className="gf-help">{count(data.left_off, "finding")} shared only between projects outside the chosen folders {data.left_off === 1 ? "is" : "are"} left off.</p>
      )}
      {REVIEW}
    </>
  );
}

/** One family: which projects hold it, its files and where each copy is. */
export function FamilyDetail({ family, data, back, marking, onMark, onPick }: {
  family: Family;
  data: Families;
  back: ReactNode;
  marking: boolean;
  onMark: (family: Family) => void;
  onPick: (id: string) => void;
}) {
  const [all, setAll] = useState(false);
  const files = all ? family.listed : family.listed.slice(0, FILES_SHOWN);
  const folderOf = (name: string) => data.projects.find((p) => p.name === name)?.folder_label;
  return (
    <>
      {back}
      <h2>{familyTitle(family)}</h2>
      <p className="map3d-sub">
        {count(family.files, "file")}, each copied into the same {family.projects.length} projects: {count(family.extra_copies, "extra copy", "extra copies")}
      </p>
      <p className="map3d-text">{kinds(family.methods)}.</p>
      <button type="button" className="gf-btn" onClick={() => onMark(family)} disabled={marking}>
        {marking ? "Marking…" : "This is intended"}
      </button>
      <p className="gf-help">
        Marks these {count(family.fingerprints.length, "finding")} as kept on purpose, so they leave this view and Overlaps and gaps. You can undo it.
      </p>
      <h3>Projects holding a copy</h3>
      <ul className="map3d-list">
        {family.projects.map((name) => (
          <li key={name}>
            <button type="button" onClick={() => onPick(`project:${name}`)}>{name}</button>
            <span>{folderOf(name) ?? "outside scope"}</span>
          </li>
        ))}
      </ul>
      <h3>Files</h3>
      <ul className="map3d-rows">
        {files.map((file) => (
          <li key={file.fingerprint}>
            <strong className="map3d-sentence">{file.name}</strong>
            {file.places.map((place, index) => (
              <span key={`${place.project}:${place.path}:${index}`} className="map3d-place gf-mono">{place.project}: {place.path}</span>
            ))}
          </li>
        ))}
      </ul>
      {family.listed.length > FILES_SHOWN && (
        <button type="button" className="map3d-back" onClick={() => setAll((v) => !v)}>
          {all ? "Show fewer" : `Show all ${family.listed.length.toLocaleString()}`}
        </button>
      )}
      {family.files > family.listed.length && (
        <p className="gf-help">Listing {family.listed.length.toLocaleString()} of {family.files.toLocaleString()} files.</p>
      )}
      {REVIEW}
    </>
  );
}

/** One project: the families it holds a copy of. */
export function FamilyProjectDetail({ project, data, back, onPick }: {
  project: FamilyProject;
  data: Families;
  back: ReactNode;
  onPick: (id: string) => void;
}) {
  const held = data.families.filter((f) => f.projects.includes(project.name));
  return (
    <>
      {back}
      <h2>{project.name}</h2>
      <p className="map3d-sub">Project{project.folder_label ? ` in ${project.folder_label}` : ", outside the chosen folders"}</p>
      <p className="map3d-text">
        Holds a copy in {count(held.length, "family", "families")} of shared files
        {project.inside > 0 ? `, and ${count(project.inside, "finding")} with every copy inside it` : ""}.
      </p>
      <ul className="map3d-list">
        {held.map((family) => (
          <li key={family.id}>
            <button type="button" onClick={() => onPick(family.id)} title={family.names.join(", ")}>
              {familyTitle(family)} <span>{family.names.slice(0, 2).join(", ")}</span>
            </button>
            <span>{count(family.files, "file")} × {family.projects.length}</span>
          </li>
        ))}
      </ul>
      {REVIEW}
    </>
  );
}

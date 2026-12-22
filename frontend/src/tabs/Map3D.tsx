// The 3D code map (plan: "The map as a working tool", slices M1, M3 and M4).
// The server works out every position (/map/space, /map/outside), does the
// searching (/graph/search, /map/locate), says what a point, a link or an
// item is and what connects it (/map/about), checks the folders not chosen
// for similar files (/map/elsewhere) and places shared files as lines
// (/map/overlaps), and groups files copied into the same projects for the
// repeated-code view (/map/families); this screen only draws and asks.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiFetch } from "../api/client";
import type { ActiveCockpitContext, ActiveCockpitContextHandler } from "../domain/cockpitContext";
import { ItemAbout, LinkAbout, PointAbout, type About, type AboutActions, type ItemRef } from "../map3d/AboutPanels";
import {
  FamiliesOverview, FamilyDetail, FamilyProjectDetail, familyScene, familyTitle, useFamilies, type Family,
} from "../map3d/Families";
import {
  CoverageLine, CoverageNote, CoveragePanel, UNCHECKED_COLOR, coverageOf, isUnchecked, type Coverage,
} from "../map3d/Coverage";
import { ElsewhereLine, ElsewherePanel, ElsewhereSummary, type Elsewhere, type ElsewhereState } from "../map3d/Elsewhere";
import {
  OVERLAP_COLOR, OverlapLineSection, OverlapPointSection, OverlapSummary, findOverlapLine, type MapOverlaps,
} from "../map3d/OverlapPanels";
import { MAP_CENTRE, MapScene, type LinkEnds, type SceneLabel, type SceneLink, type ScenePoint } from "../map3d/scene";
import "../map3d/map3d.css";

type SpacePoint = {
  id: string;
  label: string;
  kind: string;
  items: number;
  key: number;
  hidden: number;
  code: number;
  documents: number;
  links: number;
  can_open: boolean;
  position: [number, number, number];
};

type Space = {
  level: "top" | "project";
  folder: string | null;
  scope: { name: string; root: string; chosen: number };
  items: number;
  hidden: number;
  points: SpacePoint[];
  links: { source: string; target: string; weight: number }[];
  /** Null for a map that was not made from chosen folders. */
  coverage?: Coverage | null;
};

type Evidence = { file: string; line: number; project?: string };
type Between = { source: string; target: string; found_in: string; mentions: number; files: number; evidence: Evidence[] };

type OutsideLink = {
  from: string | null;
  project: string;
  direction: "mentions" | "mentioned_by";
  mentions: number;
  files: number;
  evidence: Evidence[];
};

type OutsidePoint = {
  id: string;
  kind: "project" | "github" | "machine" | "onedrive";
  label: string;
  local_project?: string | null;
  mentions: number;
  links: OutsideLink[];
  position: [number, number, number];
};

type Outside = {
  points: OutsidePoint[];
  hidden_archive: { connections: number; mentions: number };
  /** The computer the folders are on: counted, not drawn as outside. */
  this_machine?: { label: string; mentions: number; files: number } | null;
  /** One chosen folder naming another: drawn between their points, not on the ring. */
  between?: Between[];
  errors: { project: string; error: string }[];
};

type Picked = { id: string; label: string };
/** What the details panel shows: a point, a link or one item (the first that is set wins, item first). */
type Selection = { point: string | null; link: LinkEnds | null; item: Picked | null };

type SearchResult = { id: string; label: string; type: string; repo: string; relative_path: string };
type Located = { node_id: string; label: string; top: string | null; inner: string | null; hidden: boolean };

// Map drawing colours (allowed to stay local by the design guide).
const COLOR_CODE = "#84eee4";
const COLOR_DOCS = "#96c8ff";
const OUTSIDE_COLORS: Record<OutsidePoint["kind"], string> = {
  project: "#c1a6ff",
  github: "#e5f1f5",
  machine: "#ffbf75",
  onedrive: "#7fb2ff",
};
const OUTSIDE_NAMES: Record<OutsidePoint["kind"], string> = {
  project: "Another project",
  github: "GitHub repository",
  machine: "Machine",
  onedrive: "OneDrive",
};

function pathTail(path: string, parts = 2): string {
  return path.split(/[\\/]/).filter(Boolean).slice(-parts).join("/");
}

function plural(count: number, one: string, many = `${one}s`): string {
  return `${count.toLocaleString()} ${count === 1 ? one : many}`;
}

async function getJson<T>(path: string): Promise<T> {
  const response = await apiFetch(path);
  if (!response.ok) {
    let detail = `${response.status}`;
    try {
      const body = await response.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // keep the status code
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

type Props = {
  activeContext?: ActiveCockpitContext | null;
  onActiveContextChange?: ActiveCockpitContextHandler;
  /** Receives the slot in the title row where the AI button lives. */
  copilotHome?: (slot: HTMLElement | null) => void;
};

export function Map3D({ activeContext, onActiveContextChange, copilotHome }: Props) {
  const canvasRef = useRef<HTMLDivElement | null>(null);
  const sceneRef = useRef<MapScene | null>(null);
  const [folder, setFolder] = useState<string | null>(null);
  const [folderLabel, setFolderLabel] = useState("");
  const [includeHidden, setIncludeHidden] = useState(false);
  const [space, setSpace] = useState<Space | null>(null);
  const [spaceError, setSpaceError] = useState("");
  const [loading, setLoading] = useState(true);
  const [outside, setOutside] = useState<Outside | null>(null);
  const [outsideState, setOutsideState] = useState<"loading" | "ready" | "none" | "error">("loading");
  // What the code names outside the chosen folders is context, not overlap: off until asked for.
  const [showOutside, setShowOutside] = useState(false);
  // Folders and their links, or the repeated-code view: files copied into the same projects.
  const [view, setView] = useState<"folders" | "families">("folders");
  const families = useFamilies(view === "families");
  const [marking, setMarking] = useState(false);
  const [overlaps, setOverlaps] = useState<MapOverlaps | null>(null);
  const [elsewhere, setElsewhere] = useState<Elsewhere | null>(null);
  const [elsewhereState, setElsewhereState] = useState<ElsewhereState>("loading");
  const [elsewhereOpen, setElsewhereOpen] = useState(false);
  const [coverageOpen, setCoverageOpen] = useState(false);
  const [rechecking, setRechecking] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [selectedLink, setSelectedLink] = useState<LinkEnds | null>(null);
  const [selectedItem, setSelectedItem] = useState<Picked | null>(null);
  const [trail, setTrail] = useState<Selection[]>([]);
  const [about, setAbout] = useState<{ key: string; data: About | null; error: string } | null>(null);
  const [labels, setLabels] = useState<SceneLabel[]>([]);
  const [hiddenPoints, setHiddenPoints] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [searching, setSearching] = useState(false);
  const [notice, setNotice] = useState("");
  const pendingSelect = useRef<string | null>(null);
  const pickedQuery = useRef<string | null>(null); // the text a picked result put in the box: not searched again
  const handledContext = useRef<string>("");

  // One scene for the life of the screen.
  useEffect(() => {
    if (!canvasRef.current) return;
    const scene = new MapScene(canvasRef.current, {
      onPick: (id) => pickRef.current(id),
      onPickLink: (link) => pickLinkRef.current(link),
      onOpen: (id) => openRef.current(id),
      onHover: () => undefined,
      onLabels: setLabels,
    });
    sceneRef.current = scene;
    return () => {
      scene.dispose();
      sceneRef.current = null;
    };
  }, []);

  // The level being shown: all folders, or the parts of one folder.
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setSpaceError("");
    const params = new URLSearchParams();
    if (folder) params.set("folder", folder);
    if (includeHidden) params.set("include_hidden", "true");
    getJson<Space>(`/map/space${params.size ? `?${params}` : ""}`)
      .then((data) => {
        if (cancelled) return;
        setSpace(data);
        setHiddenPoints(new Set());
        const wanted = pendingSelect.current;
        pendingSelect.current = null;
        setSelected(wanted && data.points.some((p) => p.id === wanted) ? wanted : null);
      })
      .catch((error: Error) => {
        if (!cancelled) {
          setSpace(null);
          setSpaceError(error.message);
        }
      })
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [folder, includeHidden]);

  // Shared files between the points of this level, from the lookup index's overlap check.
  useEffect(() => {
    let cancelled = false;
    setOverlaps(null);
    const params = new URLSearchParams();
    if (folder) params.set("folder", folder);
    if (includeHidden) params.set("include_hidden", "true");
    getJson<MapOverlaps>(`/map/overlaps${params.size ? `?${params}` : ""}`)
      .then((data) => !cancelled && setOverlaps(data))
      .catch((error: Error) => !cancelled && setOverlaps({ status: "error", reason: error.message, lines: [], inside: {}, beyond: {} }));
    return () => {
      cancelled = true;
    };
  }, [folder, includeHidden]);

  // Outside connections take several seconds the first time; the server keeps them after that.
  useEffect(() => {
    let cancelled = false;
    getJson<Outside>("/map/outside")
      .then((data) => {
        if (cancelled) return;
        setOutside(data);
        setOutsideState("ready");
      })
      .catch((error: Error) => {
        if (!cancelled) setOutsideState(error.message.startsWith("No workspace folders") ? "none" : "error");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // The folders not chosen are checked on opening; the server keeps the answer for an hour.
  const loadElsewhere = useCallback((refresh: boolean) => {
    let cancelled = false;
    if (refresh) setRechecking(true);
    getJson<Elsewhere>(`/map/elsewhere${refresh ? "?refresh=true" : ""}`)
      .then((data) => {
        if (cancelled) return;
        setElsewhere(data);
        setElsewhereState("ready");
      })
      .catch((error: Error) => {
        if (!cancelled) setElsewhereState(error.message.startsWith("No workspace folders") ? "none" : "error");
      })
      .finally(() => !cancelled && setRechecking(false));
    return () => {
      cancelled = true;
    };
  }, []);
  useEffect(() => loadElsewhere(false), [loadElsewhere]);

  const outsideShown = useMemo(() => (space?.level === "top" && showOutside && outside ? outside.points : []), [space, outside, showOutside]);
  const betweenShown = useMemo(() => (space?.level === "top" && outside?.between ? outside.between : []), [space, outside]);
  const pointLabel = (id: string) => space?.points.find((p) => p.id === id)?.label ?? id;
  const drawnSpace = useRef<Space | null>(null);

  const maxWeight = useMemo(() => Math.max(1, ...(space?.links ?? []).map((l) => l.weight)), [space]);

  // Hand the points to the scene whenever the view, the level or the outside ring changes.
  const drawnView = useRef(view);
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return;
    if (view === "families") {
      const { points, links } = familyScene(families.data);
      scene.setData(points, links);
      if (drawnView.current !== view || drawnSpace.current !== null) {
        drawnView.current = view;
        drawnSpace.current = null;
        scene.home();
      }
      return;
    }
    drawnView.current = view;
    const points: ScenePoint[] = (space?.points ?? []).map((p) => ({
      id: p.id,
      label: p.label,
      position: p.position,
      radius: 0.03 + 0.024 * Math.log10(1 + p.items),
      color: isUnchecked(space?.coverage, p.id) ? UNCHECKED_COLOR : p.documents > p.code ? COLOR_DOCS : COLOR_CODE,
      marked: p.key > 0,
      outline: isUnchecked(space?.coverage, p.id),
    }));
    const links: SceneLink[] = (space?.links ?? []).map((l) => ({
      source: l.source,
      target: l.target,
      strength: Math.log1p(l.weight) / Math.log1p(maxWeight),
    }));
    for (const o of outsideShown) {
      points.push({
        id: o.id,
        label: o.label,
        position: o.position,
        radius: 0.034 + 0.01 * Math.log10(1 + o.mentions),
        color: OUTSIDE_COLORS[o.kind],
        outside: true,
      });
      for (const link of o.links) {
        // A link with no part to start from belongs to the chosen folder as a whole: it starts at the centre.
        links.push({ source: link.from ?? MAP_CENTRE, target: o.id, strength: 0.6, outside: true, color: OUTSIDE_COLORS[o.kind] });
      }
    }
    for (const link of betweenShown) {
      links.push({ source: link.source, target: link.target, strength: 0.6, outside: true, color: OUTSIDE_COLORS.project });
    }
    const most = Math.max(1, ...(overlaps?.lines ?? []).map((l) => l.count));
    for (const line of overlaps?.lines ?? []) {
      // Faint for one shared file, full strength for the most shared pair on this level.
      links.push({ source: line.source, target: line.target, strength: 0.4 + 0.6 * (Math.log1p(line.count) / Math.log1p(most)), color: OVERLAP_COLOR });
    }
    scene.setData(points, links);
    // A new level starts from the home view; outside points arriving later keep the camera where it is.
    if (drawnSpace.current !== space) {
      drawnSpace.current = space;
      scene.home();
    }
  }, [space, outsideShown, betweenShown, maxWeight, overlaps, view, families.data]);

  useEffect(() => {
    sceneRef.current?.setHidden(hiddenPoints);
  }, [hiddenPoints]);

  useEffect(() => {
    // A family hub's projects are spread round the shell: keep the whole view rather than fly in.
    sceneRef.current?.select(selected, view === "folders");
    const point = space?.points.find((p) => p.id === selected);
    if (point) onActiveContextChange?.({ kind: "cluster", source: "map", clusterId: point.id, label: point.label });
  }, [selected]); // eslint-disable-line react-hooks/exhaustive-deps

  const open = useCallback((id: string) => {
    const point = space?.points.find((p) => p.id === id);
    if (!point?.can_open) return;
    setFolderLabel(point.label);
    setNotice("");
    setTrail([]);
    setSelectedItem(null);
    setSelectedLink(null);
    setFolder(point.id);
  }, [space]);
  const openRef = useRef(open);
  openRef.current = open;

  // Moving between point, link and item panels keeps a trail for "Back".
  function show(next: Selection) {
    const current: Selection = { point: selected, link: selectedLink, item: selectedItem };
    if (current.point || current.link || current.item) setTrail((t) => [...t.slice(-19), current]);
    setElsewhereOpen(false);
    setCoverageOpen(false);
    setSelectedItem(next.item);
    setSelectedLink(next.link);
    setSelected(next.point);
  }

  function clearSelection() {
    setTrail([]);
    setElsewhereOpen(false);
    setCoverageOpen(false);
    setSelectedItem(null);
    setSelectedLink(null);
    setSelected(null);
  }

  function back() {
    const previous = trail[trail.length - 1];
    setTrail((t) => t.slice(0, -1));
    setSelectedItem(previous?.item ?? null);
    setSelectedLink(previous?.link ?? null);
    setSelected(previous?.point ?? null);
  }

  function showLink(link: LinkEnds) {
    // A line in the repeated-code view is explained by its family.
    const family = [link.source, link.target].find((id) => id.startsWith("family:"));
    if (view === "families" && family) {
      show({ point: family, link: null, item: null });
      return;
    }
    // A link to the outside ring is explained by its outside point.
    const outsideEnd = [link.source, link.target].find((id) => id.startsWith("outside:"));
    if (outsideEnd) show({ point: outsideEnd, link: null, item: null });
    else show({ point: null, link, item: null });
  }

  function showItem(item: Picked) {
    show({ point: selected, link: null, item });
    void goToNode(item.id, item.label, false);
  }

  const pickRef = useRef<(id: string | null) => void>(() => undefined);
  pickRef.current = (id) => (id ? show({ point: id, link: null, item: null }) : clearSelection());
  const pickLinkRef = useRef<(link: LinkEnds) => void>(() => undefined);
  pickLinkRef.current = showLink;

  const aboutActions: AboutActions = {
    onItem: (item: ItemRef) => showItem({ id: item.id, label: item.label }),
    onPoint: (id) => show({ point: id, link: null, item: null }),
    onLink: (source, target) => show({ point: null, link: { source, target }, item: null }),
  };

  function backToAll() {
    pendingSelect.current = folder;
    clearSelection();
    setFolder(null);
    setFolderLabel("");
    setNotice("");
  }

  // Search runs on the server; the map then opens the folder that holds the result.
  useEffect(() => {
    const text = query.trim();
    if (text.length < 2 || pickedQuery.current === query) {
      setResults([]);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      setSearching(true);
      getJson<{ results: SearchResult[] }>(`/graph/search?q=${encodeURIComponent(text)}&limit=8`)
        .then((data) => !cancelled && setResults(data.results))
        .catch(() => !cancelled && setResults([]))
        .finally(() => !cancelled && setSearching(false));
    }, 250);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query]);

  const goToNode = useCallback(async (nodeId: string, label: string, announce = true) => {
    try {
      const found = await getJson<Located>(`/map/locate?node_id=${encodeURIComponent(nodeId)}`);
      if (!found.top) {
        setNotice(`${label} is not on this map.`);
        return;
      }
      const target = found.inner ?? found.top;
      const folderName = pathTail(found.top, 1);
      const part = found.inner ? pathTail(found.inner.split("::").pop() ?? "", 1) : "";
      const place = part && part !== found.label ? `${part} in ${folderName}` : folderName;
      if (announce || found.hidden) setNotice(`Found ${found.label} in ${place}.${found.hidden ? " It is a hidden item, so hidden items are now shown." : ""}`);
      if (found.hidden && !includeHidden) setIncludeHidden(true);
      if (found.inner && folder !== found.top) {
        pendingSelect.current = target;
        setFolderLabel(pathTail(found.top, 1));
        setFolder(found.top);
      } else if (!found.inner && folder !== null) {
        pendingSelect.current = target;
        setFolder(null);
      } else {
        setSelected(target);
        sceneRef.current?.select(target, true);
      }
    } catch (error) {
      setNotice(`Could not find ${label} on the map: ${(error as Error).message}`);
    }
  }, [folder, includeHidden]);

  function pickResult(result: SearchResult) {
    setResults([]);
    if (view !== "folders") switchView("folders");
    pickedQuery.current = result.label;
    setQuery(result.label);
    show({ point: selected, link: null, item: { id: result.id, label: result.label } });
    void goToNode(result.id, result.label);
  }

  // Other screens can send a node or a folder here.
  useEffect(() => {
    if (!activeContext || activeContext.source === "map") return;
    const key = JSON.stringify(activeContext);
    if (handledContext.current === key) return;
    handledContext.current = key;
    if (activeContext.kind === "node") {
      setSelectedItem({ id: activeContext.nodeId, label: activeContext.label ?? activeContext.nodeId });
      void goToNode(activeContext.nodeId, activeContext.label ?? activeContext.nodeId);
    }
    if (activeContext.kind === "cluster") {
      pendingSelect.current = activeContext.clusterId;
      if (folder !== null) setFolder(null);
      else setSelected(activeContext.clusterId);
    }
  }, [activeContext, goToNode, folder]);

  const selectedPoint = space?.points.find((p) => p.id === selected) ?? null;
  const selectedOutside = outsideShown.find((p) => p.id === selected) ?? null;
  /** ", docs" when a ring link starts at one part of the chosen folder rather than the folder's own point. */
  const partName = (link: OutsideLink) => {
    const part = link.from ? space?.points.find((p) => p.id === link.from)?.label : null;
    return part && part !== link.project ? `, ${part}` : "";
  };
  const selectedOverlap = selectedLink ? findOverlapLine(overlaps, selectedLink.source, selectedLink.target) : null;
  const showOverlapLine = (source: string, target: string) => show({ point: null, link: { source, target }, item: null });
  const selectedBetween = selectedLink
    ? betweenShown.find((b) => (b.source === selectedLink.source && b.target === selectedLink.target)
      || (b.source === selectedLink.target && b.target === selectedLink.source)) ?? null
    : null;

  // Ask the server about the item, link or point in the panel (item first).
  const aboutPath = useMemo(() => {
    const params = new URLSearchParams();
    if (selectedItem) {
      params.set("node_id", selectedItem.id);
      return `/map/about?${params}`;
    }
    if (folder) params.set("folder", folder);
    if (includeHidden) params.set("include_hidden", "true");
    if (selectedLink && !selectedBetween) {
      params.set("source", selectedLink.source);
      params.set("target", selectedLink.target);
      return `/map/about?${params}`;
    }
    if (!selectedLink && selectedPoint) {
      params.set("point", selectedPoint.id);
      return `/map/about?${params}`;
    }
    return "";
  }, [selectedItem, selectedLink, selectedBetween, selectedPoint, folder, includeHidden]);

  useEffect(() => {
    if (!aboutPath) return;
    let cancelled = false;
    setAbout({ key: aboutPath, data: null, error: "" });
    getJson<About>(aboutPath)
      .then((data) => !cancelled && setAbout({ key: aboutPath, data, error: "" }))
      .catch((error: Error) => !cancelled && setAbout({ key: aboutPath, data: null, error: error.message }));
    return () => {
      cancelled = true;
    };
  }, [aboutPath]);

  useEffect(() => {
    sceneRef.current?.selectLink(selectedLink);
  }, [selectedLink]);

  const aboutNow = about && about.key === aboutPath ? about : null;
  const aboutWaiting = !aboutNow || (!aboutNow.data && !aboutNow.error);
  const aboutStatus = aboutWaiting
    ? <p className="gf-help" role="status">Reading what connects it…</p>
    : aboutNow?.error ? <p className="gf-message" data-tone="danger">Could not read it: {aboutNow.error}</p> : null;
  const backButton = (
    <button type="button" className="map3d-back" onClick={trail.length ? back : clearSelection}>
      {trail.length ? "← Back" : "← All points"}
    </button>
  );

  const scope = space?.scope;
  const levelName = space?.level === "project" ? "part" : "folder";
  const sortedPoints = [...(space?.points ?? [])].sort((a, b) => b.items - a.items);

  function openElsewhere() {
    clearSelection();
    setElsewhereOpen(true);
  }

  function openCoverage() {
    if (view !== "folders") setView("folders");
    clearSelection();
    setCoverageOpen(true);
  }

  const coverage = space?.coverage ?? null;
  // At the top level each point is a chosen folder; inside one, every part shares that folder's check.
  const uncheckedShown = sortedPoints.filter((p) => isUnchecked(coverage, p.id)).length;

  function switchView(next: "folders" | "families") {
    clearSelection();
    setView(next);
  }

  async function markIntended(family: Family) {
    setMarking(true);
    try {
      await families.markIntended(family);
      clearSelection();
    } catch (error) {
      setNotice(`Could not mark ${familyTitle(family)}: ${(error as Error).message}`);
    } finally {
      setMarking(false);
    }
  }

  const selectedFamily = view === "families" ? families.data?.families.find((f) => f.id === selected) ?? null : null;
  const selectedProject = view === "families" ? families.data?.projects.find((p) => p.id === selected) ?? null : null;
  const pickInView = (id: string) => show({ point: id, link: null, item: null });

  function togglePoint(id: string) {
    setHiddenPoints((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  return (
    <div className="gf-page map3d-page">
      <div className="gf-page-head map3d-head">
        <div className="map3d-title">
          <h1>Code map</h1>
          <p>
            {scope?.name ? <><strong>{scope.name}</strong>: {plural(scope.chosen, "folder")} in <span className="gf-mono" title={scope.root}>{pathTail(scope.root)}</span> · </> : null}
            {elsewhereState === "loading" || elsewhereState === "ready" ? <><ElsewhereLine state={elsewhereState} data={elsewhere} onOpen={openElsewhere} /> · </> : null}
            <a href="#scope">Change&nbsp;folders&nbsp;→</a>
          </p>
          {coverage && <CoverageLine coverage={coverage} onOpen={openCoverage} />}
        </div>
        <div className="map3d-copilot-home" ref={copilotHome} />
        <div className="map3d-search" role="search">
          <input
            id="map3d-search"
            className="gf-input"
            type="search"
            aria-label="Find on the map"
            placeholder="Find a file, function or document"
            value={query}
            autoComplete="off"
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && results[0]) pickResult(results[0]);
              if (event.key === "Escape") setResults([]);
            }}
            aria-controls="map3d-results"
          />
          {(results.length > 0 || searching) && (
            <ul id="map3d-results" className="map3d-results" role="listbox" aria-label="Search results">
              {searching && !results.length ? <li className="map3d-results-note">Searching…</li> : null}
              {results.map((result) => (
                <li key={result.id} role="option" aria-selected="false">
                  <button type="button" onClick={() => pickResult(result)}>
                    <strong>{result.label}</strong>
                    <span className="gf-mono">{result.repo ? `${result.repo} · ` : ""}{result.relative_path}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="map3d-actions">
          <div className="map3d-views" role="group" aria-label="What the map shows">
            <button type="button" className="gf-btn map3d-toggle" aria-pressed={view === "folders"} onClick={() => switchView("folders")}>Folders</button>
            <button type="button" className="gf-btn map3d-toggle" aria-pressed={view === "families"} onClick={() => switchView("families")}
              title="Files copied into the same projects, grouped">Repeated code</button>
          </div>
          {view === "folders" && space?.level === "project" && (
            <button type="button" className="gf-btn" onClick={backToAll}>← All folders</button>
          )}
          <button type="button" className="gf-btn" onClick={() => sceneRef.current?.home()}>Home view</button>
          {view === "folders" && <button
            type="button"
            className="gf-btn map3d-toggle"
            aria-pressed={includeHidden}
            onClick={() => setIncludeHidden((value) => !value)}
            title="Hidden items are tests, archive copies and other low-signal items"
          >
            {includeHidden ? `Hide the ${plural(space?.hidden ?? 0, "hidden item")} again` : `Show ${plural(space?.hidden ?? 0, "hidden item")}`}
          </button>}
        </div>
      </div>

      {notice && <p className="gf-message" data-tone="info" role="status">{notice}</p>}

      <div className="map3d-layout">
        <div className="map3d-stage">
          <div className="map3d-canvas" ref={canvasRef} aria-label="3D map. Drag to turn it, scroll to zoom, click a point or a line to see what connects it, double-click a folder to open it." role="img" />
          <div className="map3d-labels" aria-hidden="true">
            {labels.map((label) => (
              <span
                key={label.id}
                className={`map3d-label${label.outside ? " is-outside" : ""}${label.selected ? " is-selected" : ""}${label.faded ? " is-faded" : ""}`}
                style={{ transform: `translate(${label.x}px, ${label.y}px)` }}
              >
                {label.label}
              </span>
            ))}
          </div>
          <div className="map3d-crumb">
            {view === "families" ? (
              <><strong>Repeated code</strong>{families.data ? <span> · {plural(families.data.families.length, "family", "families")} · {plural(families.data.projects.filter((p) => p.families > 0).length, "project")}</span> : null}</>
            ) : space?.level === "project" ? <>All folders › <strong>{folderLabel || pathTail(space.folder ?? "", 1)}</strong></> : <strong>All folders</strong>}
            {view === "folders" && space ? <span> · {plural(space.points.length, levelName)} · {plural(space.items, "item")}</span> : null}
          </div>
          {view === "folders" && loading && <p className="map3d-overlay" role="status">Loading the map…</p>}
          {view === "folders" && !loading && spaceError && (
            <div className="map3d-overlay">
              <p>The map could not load: {spaceError}</p>
              <p><a href="#scope">Choose folders on Scope →</a></p>
            </div>
          )}
          {view === "folders" && !loading && !spaceError && space && space.points.length === 0 && (
            <div className="map3d-overlay">
              <p>Nothing to show at this level.</p>
              {space.hidden > 0 && !includeHidden ? <button type="button" className="gf-btn" onClick={() => setIncludeHidden(true)}>Show hidden items</button> : null}
            </div>
          )}
        </div>

        <aside className="gf-panel map3d-side" aria-label="Details">
          {view === "families" ? (
            <div className="gf-panel-body map3d-detail">
              {selectedFamily && families.data ? (
                <FamilyDetail family={selectedFamily} data={families.data} back={backButton} marking={marking} onMark={markIntended} onPick={pickInView} />
              ) : selectedProject && families.data ? (
                <FamilyProjectDetail project={selectedProject} data={families.data} back={backButton} onPick={pickInView} />
              ) : (
                <FamiliesOverview data={families.data} state={families.state} error={families.error} marked={families.marked}
                  onUndo={() => void families.undo().catch((error: Error) => setNotice(`Could not undo: ${error.message}`))} onPick={pickInView} />
              )}
            </div>
          ) : selectedItem ? (
            <div className="gf-panel-body map3d-detail">
              {backButton}
              <h2>{selectedItem.label}</h2>
              {aboutNow?.data?.kind === "item" ? <ItemAbout about={aboutNow.data} actions={aboutActions} /> : aboutStatus}
            </div>
          ) : selectedLink && selectedBetween ? (
            <div className="gf-panel-body map3d-detail">
              {backButton}
              <h2>{pointLabel(selectedBetween.source)} → {pointLabel(selectedBetween.target)}</h2>
              <p className="map3d-sub">One chosen folder names another</p>
              <p className="map3d-text">
                <strong>{pointLabel(selectedBetween.source)}</strong> mentions <strong>{pointLabel(selectedBetween.target)}</strong> {plural(selectedBetween.mentions, "time")} in {plural(selectedBetween.files, "file")}.
              </p>
              <ul className="map3d-evidence">
                {selectedBetween.evidence.map((item) => (
                  <li key={`${item.project ?? ""}${item.file}:${item.line}`} className="gf-mono">
                    {item.project ? `${item.project}: ` : ""}{item.file}:{item.line}
                  </li>
                ))}
              </ul>
            </div>
          ) : selectedLink ? (
            <div className="gf-panel-body map3d-detail">
              {backButton}
              <h2>{pointLabel(selectedLink.source)} ↔ {pointLabel(selectedLink.target)}</h2>
              <p className="map3d-sub">Link between two {levelName}s</p>
              {selectedOverlap && <OverlapLineSection line={selectedOverlap} label={pointLabel} />}
              {selectedOverlap && <h3>Code and document links</h3>}
              {aboutNow?.data?.kind === "link" ? <LinkAbout about={aboutNow.data} actions={aboutActions} /> : aboutStatus}
            </div>
          ) : selectedPoint ? (
            <div className="gf-panel-body map3d-detail">
              {backButton}
              <h2>{selectedPoint.label}</h2>
              <p className="map3d-sub">{space?.level === "project" ? `In ${folderLabel || pathTail(space.folder ?? "", 1)}` : "Folder"}</p>
              <dl className="map3d-facts">
                <div><dt>Items</dt><dd>{selectedPoint.items.toLocaleString()}</dd></div>
                <div><dt>Key items</dt><dd>{selectedPoint.key.toLocaleString()}</dd></div>
                <div><dt>Code</dt><dd>{selectedPoint.code.toLocaleString()}</dd></div>
                <div><dt>Documents</dt><dd>{selectedPoint.documents.toLocaleString()}</dd></div>
                <div><dt>Hidden</dt><dd>{selectedPoint.hidden.toLocaleString()}</dd></div>
                <div><dt>Linked {levelName}s</dt><dd>{selectedPoint.links.toLocaleString()}</dd></div>
              </dl>
              {selectedPoint.can_open && (
                <button type="button" className="gf-btn gf-btn-primary" onClick={() => open(selectedPoint.id)}>Open {selectedPoint.label}</button>
              )}
              <CoverageNote folder={coverageOf(coverage, space?.level === "project" ? folder : selectedPoint.id)} />
              {overlaps && <OverlapPointSection id={selectedPoint.id} data={overlaps} label={pointLabel} onLine={showOverlapLine} />}
              {aboutNow?.data?.kind === "point" ? <PointAbout about={aboutNow.data} level={levelName} actions={aboutActions} /> : aboutStatus}
            </div>
          ) : selectedOutside ? (
            <div className="gf-panel-body map3d-detail">
              {backButton}
              <h2>{selectedOutside.label}</h2>
              <p className="map3d-sub">{OUTSIDE_NAMES[selectedOutside.kind]}, outside the chosen folders{selectedOutside.local_project ? ` (local project ${selectedOutside.local_project})` : ""}</p>
              {selectedOutside.links.map((link, index) => (
                <div className="map3d-outside-link" key={`${link.project}-${link.direction}-${index}`}>
                  <p>
                    {link.direction === "mentions"
                      ? <><strong>{link.project}{partName(link)}</strong> mentions it {plural(link.mentions, "time")} in {plural(link.files, "file")}.</>
                      : <>It mentions <strong>{link.project}</strong> {plural(link.mentions, "time")} in {plural(link.files, "file")}.</>}
                  </p>
                  <ul className="map3d-evidence">
                    {link.evidence.map((item) => (
                      <li key={`${item.project ?? ""}${item.file}:${item.line}`} className="gf-mono">
                        {item.project ? `${item.project}: ` : ""}{item.file}:{item.line}
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          ) : elsewhereOpen && elsewhere ? (
            <div className="gf-panel-body map3d-detail">
              <button type="button" className="map3d-back" onClick={() => setElsewhereOpen(false)}>← All points</button>
              <ElsewherePanel data={elsewhere} checking={rechecking} onRecheck={() => loadElsewhere(true)} />
            </div>
          ) : coverageOpen && coverage ? (
            <div className="gf-panel-body map3d-detail">
              <button type="button" className="map3d-back" onClick={() => setCoverageOpen(false)}>← All points</button>
              <CoveragePanel coverage={coverage} />
            </div>
          ) : (
            <div className="gf-panel-body map3d-detail">
              <h2>{space?.level === "project" ? "Parts of this folder" : "Folders on this map"}</h2>
              <p className="gf-help">Bigger points hold more items; a ring marks key items. Untick a {levelName} to hide it.</p>
              <ul className="map3d-list map3d-points">
                {sortedPoints.map((point) => (
                  <li key={point.id}>
                    <input
                      type="checkbox"
                      checked={!hiddenPoints.has(point.id)}
                      onChange={() => togglePoint(point.id)}
                      aria-label={`Show ${point.label}`}
                    />
                    <button type="button" onClick={() => show({ point: point.id, link: null, item: null })} disabled={hiddenPoints.has(point.id)}>{point.label}</button>
                    <span>{isUnchecked(coverage, point.id) ? "not checked · " : ""}{point.items.toLocaleString()}</span>
                  </li>
                ))}
              </ul>
              <h3>Shared files</h3>
              {space?.level === "project" && <CoverageNote folder={coverageOf(coverage, folder)} />}
              <OverlapSummary data={overlaps} unchecked={uncheckedShown} label={pointLabel} onLine={showOverlapLine} />
              {space?.level === "top" && (
                <>
                  <ElsewhereSummary state={elsewhereState} data={elsewhere} onOpen={openElsewhere} />
                  <h3>Outside the chosen folders</h3>
                  {outsideState === "loading" && <p className="gf-help" role="status">Finding outside connections… the first time takes up to about 15 seconds.</p>}
                  {outsideState === "none" && <p className="gf-help">Save folders on Scope to see outside connections.</p>}
                  {outsideState === "error" && <p className="gf-help">Outside connections could not be read.</p>}
                  {outsideState === "ready" && outside && (
                    <>
                      <p className="gf-help">
                        The code names {plural(outside.points.length, "repository or project", "repositories and projects")} outside these folders.
                        {showOutside ? " They are drawn on the outer ring." : " They are left off the map so shared files stand out."}
                      </p>
                      {outside.points.length > 0 && (
                        <button type="button" className="gf-btn map3d-toggle" aria-pressed={showOutside} onClick={() => setShowOutside((value) => !value)}>
                          {showOutside ? "Hide what the code names outside" : "Show what the code names outside"}
                        </button>
                      )}
                      {showOutside && <ul className="map3d-list">
                        {outside.points.map((point) => (
                          <li key={point.id}>
                            <i className="map3d-swatch" style={{ background: OUTSIDE_COLORS[point.kind] }} aria-hidden="true" />
                            <button type="button" onClick={() => show({ point: point.id, link: null, item: null })}>{point.label}</button>
                            <span>{OUTSIDE_NAMES[point.kind]}</span>
                          </li>
                        ))}
                      </ul>}
                      {betweenShown.length > 0 && (
                        <>
                          <h3>Between the chosen folders</h3>
                          {betweenShown.map((link) => (
                            <div className="map3d-outside-link" key={`${link.source}->${link.target}`}>
                              <p>
                                <strong>{pointLabel(link.source)}</strong> mentions <strong>{pointLabel(link.target)}</strong> {plural(link.mentions, "time")} in {plural(link.files, "file")}.
                              </p>
                              <ul className="map3d-evidence">
                                {link.evidence.map((item) => (
                                  <li key={`${item.project ?? ""}${item.file}:${item.line}`} className="gf-mono">
                                    {item.project ? `${item.project}: ` : ""}{item.file}:{item.line}
                                  </li>
                                ))}
                              </ul>
                            </div>
                          ))}
                        </>
                      )}
                      {outside.hidden_archive.connections > 0 && (
                        <p className="gf-help">{plural(outside.hidden_archive.connections, "connection")} found only in archive folders {outside.hidden_archive.connections === 1 ? "is" : "are"} hidden.</p>
                      )}
                      {outside.this_machine && outside.this_machine.mentions > 0 && (
                        <p className="gf-help">{outside.this_machine.label} is this computer, so its {plural(outside.this_machine.mentions, "mention")} in {plural(outside.this_machine.files, "file")} are not drawn as outside.</p>
                      )}
                    </>
                  )}
                </>
              )}
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}

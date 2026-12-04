import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { apiErrorMessage, apiFetch } from "../api/client";
import { isHarborExample } from "../example/harbor";
import "./documentEvidence.css";

const HarborAtlas = lazy(() => import("../example/HarborAtlas"));

interface EvidenceNode {
  id: string; title: string; kind: string; detail: string; document: string | null; url: string | null;
  listed: boolean; has_related_map: boolean;
}
interface Edge {
  source: string; target: string; label: string; evidence: string;
  status: "recorded" | "overlap" | "older" | "proposed";
}
interface Trail { title: string; checked: string; focus: string; nodes: EvidenceNode[]; edges: Edge[] }
const colors = { recorded: "#67dbc9", overlap: "#c5a7ff", proposed: "#f7c877", older: "#f7c877" };
const labels = { recorded: "Documented", overlap: "Thematic overlap", proposed: "Proposed", older: "Older copy" };

function Orbit({ trail, selected, select }: { trail: Trail; selected: string; select: (id: string) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number; yaw: number; pitch: number } | null>(null);
  const [width, setWidth] = useState(640);
  const [angle, setAngle] = useState({ yaw: 0, pitch: 0.1 });
  useEffect(() => {
    if (!box.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(box.current);
    return () => observer.disconnect();
  }, []);
  // An orbit around the search result. Project depth onto radius, height and marker size.
  const others = trail.nodes.filter(n => n.id !== trail.focus);
  const ordered = [trail.nodes.find(n => n.id === trail.focus)!, ...others];
  const height = width < 550 ? 365 : 350;
  const points = ordered.map((n, i) => {
    const theta = 2 * Math.PI * (i - 1) / Math.max(others.length, 1) - Math.PI / 2;
    const ring = i > 0 ? 1 : 0;
    const x = ring * Math.cos(theta), y = ring * Math.sin(theta), z = ring * 0.45 * Math.cos(2 * theta);
    const rx = x * Math.cos(angle.yaw) - z * Math.sin(angle.yaw);
    const rz = x * Math.sin(angle.yaw) + z * Math.cos(angle.yaw);
    const ry = y * Math.cos(angle.pitch) - rz * Math.sin(angle.pitch);
    const depth = rz * Math.cos(angle.pitch) + y * Math.sin(angle.pitch);
    const scale = 3.5 / (3.5 - depth);
    return { n, x: width / 2 + rx * Math.max(18, width / 2 - 89) * scale * .87,
      y: height / 2 + ry * 105 * scale, size: (n.id === selected ? 10 : 8) * scale, depth };
  });
  const byId = new Map(points.map(p => [p.n.id, p]));
  return <>
    <div ref={box} className="evidence-orbit" style={{ height }} onPointerDown={e => {
      if ((e.target as Element).closest("button") || e.button !== 0) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      drag.current = { x: e.clientX, y: e.clientY, ...angle };
    }} onPointerMove={e => {
      const d = drag.current;
      if (d) setAngle({ yaw: d.yaw + (e.clientX - d.x) / 110,
        pitch: Math.max(-1.25, Math.min(1.25, d.pitch + (e.clientY - d.y) / 160)) });
    }} onLostPointerCapture={() => { drag.current = null; }}>
      <svg aria-hidden="true" width={width} height={height} className="evidence-lines">
        {trail.edges.map((edge, i) => {
          const a = byId.get(edge.source)!, b = byId.get(edge.target)!;
          return <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y}
            stroke={colors[edge.status]} strokeWidth={edge.source === selected || edge.target === selected ? 2.5 : 1.2}
            strokeDasharray={edge.status === "overlap" || edge.status === "proposed" ? "6 5" : undefined} />;
        })}
      </svg>
      {points.map(p => <button type="button" key={p.n.id} aria-pressed={selected === p.n.id}
        className="evidence-point" style={{ left: p.x, top: p.y, zIndex: selected === p.n.id ? 50 : Math.round(12 + p.depth * 7) }}
        onClick={() => select(p.n.id)}><i aria-hidden="true" style={{ width: p.size * 2, height: p.size * 2 }} />
        <span>{p.n.title}</span></button>)}
    </div>
    <div className="evidence-controls"><span>Drag to orbit</span>
      <button type="button" onClick={() => setAngle(a => ({ ...a, yaw: a.yaw + Math.PI / 6 }))}>Rotate</button>
      <button type="button" onClick={() => setAngle({ yaw: 0, pitch: .1 })}>Reset view</button>
    </div>
  </>;
}

export default function DocumentEvidence({ handle, onBack, onRelated, onPrevious, backLabel = "Search results", example = false }: {
  handle: string; onBack?: () => void; onRelated: (handle: string) => void; onPrevious?: () => void; backLabel?: string; example?: boolean;
}) {
  const [trail, setTrail] = useState<Trail | null>(null);
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      const response = await apiFetch("/api/documents/evidence" + (example ? "?example=true" : ""), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ handle }), signal: controller.signal,
      });
      if (!response.ok) throw new Error(await apiErrorMessage(response, "Could not load this evidence map."));
      const data: Trail = await response.json();
      if (!controller.signal.aborted) { setSelected(data.focus); setTrail(data); }
    }
    load().catch(e => { if (!controller.signal.aborted) setError(String(e.message || e)); });
    return () => controller.abort();
  }, [handle, example]);
  const node = trail?.nodes.find(n => n.id === selected);
  const edges = trail?.edges.filter(e => e.source === selected || e.target === selected) ?? [];
  if (trail && isHarborExample(trail)) return <Suspense fallback={<p role="status">Opening example map…</p>}>
    <HarborAtlas initial={trail.focus} onBack={onBack} backLabel={backLabel}/>
  </Suspense>;
  return <section className="document-evidence" aria-label="Document evidence map">
    {onBack && <button type="button" onClick={onBack}>← {backLabel}</button>}
    {onPrevious && <button type="button" onClick={onPrevious}>← Previous map</button>}
    {error && <p role="alert">{error}</p>}
    {!trail && !error && <p role="status">Loading evidence…</p>}
    {trail && node && <>
      <h3>{trail.title}</h3>
      {trail.checked && <p className="evidence-date">Evidence checked {trail.checked}</p>}
      {trail.nodes.length > 1 && <Orbit trail={trail} selected={selected} select={setSelected} />}
      <label className="evidence-picker">Inspect evidence <select value={selected} onChange={e => setSelected(e.target.value)}>
        {trail.nodes.map(n => <option key={n.id} value={n.id}>{n.title}</option>)}
      </select></label>
      <article className="evidence-detail">
        <small>{node.kind}</small><h4>{node.title}</h4><p>{node.detail}</p>
        {node.document && <code>{node.document}</code>}
        {node.url ? <a className="evidence-open" href={node.url} target="_blank" rel="noopener noreferrer">
          {node.document ? "Open document in OneDrive" : "Open source"} ↗</a> :
          node.document && <p>{node.listed ? "No web location is configured for this listed document."
            : "This document is absent from the current listing. Check whether it moved or the listing needs a refresh."}</p>}
        {node.has_related_map && node.document && <button type="button" className="evidence-related"
          onClick={() => onRelated(node.document!)}>Explore this document’s map →</button>}
      </article>
      {edges.length > 0 ? <ul className="evidence-connections" aria-label="Connections">
        {edges.map((e, i) => {
          const other = trail.nodes.find(n => n.id === (e.source === selected ? e.target : e.source))!;
          return <li key={i}><small style={{ color: colors[e.status] }}>{labels[e.status]}</small>
            <strong>{e.label}</strong><p>{e.evidence}</p>
            <button type="button" onClick={() => setSelected(other.id)}>{other.title} →</button>
          </li>;
        })}
      </ul> : <p>No recorded connections for this document.</p>}
    </>}
  </section>;
}

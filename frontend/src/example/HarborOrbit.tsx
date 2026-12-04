import { useEffect, useRef, useState } from "react";
import { nodeStatus, statusLabels, trail, type Connection } from "./harbor";
import { harborGroups, type HarborLayers } from "./useHarborLayers";

type Vertex = [number, number, number];
const coordinates: Record<string, Vertex> = {
  plan: [-.92, -.82, -.12], decision: [-.34, -.74, .12], change: [.27, -.85, -.20], feedRelease: [.90, -.79, -.06],
  older: [-.96, -.03, -.15], release: [-.32, -.01, .32], test: [.29, .04, -.10], boardChange: [.93, -.06, .04],
  proposal: [-.90, .79, -.22], copy: [-.33, .75, .12], comparison: [.29, .78, -.10], baseline: [.92, .78, -.12],
};
const compactCoordinates: Record<string, Vertex> = {
  plan: [-.94,-.94,-.1], decision: [0,-.88,.06], change: [.93,-.94,-.14],
  older: [-.94,-.32,-.13], test: [0,-.31,.05], feedRelease: [.93,-.30,-.08],
  proposal: [-.94,.27,-.1], release: [0,.27,.22], boardChange: [.93,.26,.02],
  copy: [-.93,.83,.02], comparison: [0,.84,-.13], baseline: [.93,.83,-.05],
};
const hues: Record<string, string> = { recorded: "#7de5e0", older: "#ffc478", proposed: "#b9a2fa" };
const stars = Array.from({ length: 94 }, (_, i) => ({
  x: ((i * 197 + i * i * 7) % 991) / 991, y: ((i * 167 + 43) % 401) / 401,
}));
const ring = Array.from({ length: 121 }, (_, i) => i * Math.PI / 60);
const origin = { yaw: 0, pitch: 0 };

export function HarborOrbit({ selected, edge, onNode, onEdge, layers }: {
  selected: string | null; edge: Connection | null; onNode: (id: string) => void; onEdge: (edge: Connection) => void;
  layers: HarborLayers;
}) {
  const canvas = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 800, h: 382 });
  const [angle, setAngle] = useState(origin);
  const drag = useRef<{ x: number; y: number; yaw: number; pitch: number } | null>(null);
  useEffect(() => {
    if (!canvas.current) return;
    const observer = new ResizeObserver(([entry]) => setSize({ w: entry.contentRect.width, h: entry.contentRect.height }));
    observer.observe(canvas.current);
    return () => observer.disconnect();
  }, []);

  const { w, h } = size;
  function project([x, y, z]: Vertex) {
    const rx = x * Math.cos(angle.yaw) - z * Math.sin(angle.yaw);
    const rz = x * Math.sin(angle.yaw) + z * Math.cos(angle.yaw);
    const ry = y * Math.cos(angle.pitch) - rz * Math.sin(angle.pitch);
    const depth = rz * Math.cos(angle.pitch) + y * Math.sin(angle.pitch);
    const scale = 4 / (4 - depth);
    return { x: w / 2 + rx * scale * Math.max(75, w / 2 - (w < 440 ? 53 : 69)),
      y: h / 2 - 8 + ry * scale * (h / 2 - 47), depth, scale };
  }
  const compact = w < 720;
  const layout = compact ? compactCoordinates : coordinates;
  const nodes = trail.nodes.filter(node => layers.visible(node.id));
  const edges = trail.edges.filter(layers.visible);
  const points = Object.fromEntries(nodes.map(n => [n.id, project(layout[n.id])]));
  const marked = (id: string) => id === selected || edge?.source === id || edge?.target === id;
  return <div className="ha-stage" data-compact={compact}>
    <div className="ha-stage-title"><span>3D evidence map</span><span role="status">{nodes.length} sources <b>·</b> {edges.length} connections</span></div>
    <fieldset className="ha-layers"><legend>Visible source groups</legend>
      {harborGroups.map(group => <label key={group}><input type="checkbox" checked={!layers.hidden.includes(group)} onChange={() => layers.toggle(group)}/>{group}</label>)}
    </fieldset>
    <div className="ha-space" ref={canvas} onPointerDown={e => {
      if (e.button !== 0 || (e.target as Element).closest("button, .ha-edge-hit")) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      drag.current = { x: e.clientX, y: e.clientY, ...angle };
    }} onPointerMove={e => {
      if (drag.current) setAngle({ yaw: drag.current.yaw + (e.clientX - drag.current.x) / 190,
        pitch: Math.min(1.1, Math.max(-1.1, drag.current.pitch + (e.clientY - drag.current.y) / 220)) });
    }} onLostPointerCapture={() => { drag.current = null; }}>
      <svg className="ha-sky" width={w} height={h} aria-hidden="true">
        {stars.map((s, i) => <circle key={i} cx={s.x*w} cy={s.y*h} r={i%7 === 0 ? 1.3 : .7} fill={i%3 === 0 ? "#91bac8" : "#668da9"} opacity={.32 + (i%4)*.13} />)}
        {[.40, .70, 1.02, 1.35].map((r, i) => <polyline key={r} fill="none" stroke={i%2 ? "#476275" : "#446977"} opacity=".43"
          strokeDasharray={i%2 ? "2 6" : undefined} points={ring.map(t => {
            const p = project([r*Math.cos(t), .18+r*.35*Math.sin(t)-r*.22*Math.cos(t), r*.64*Math.sin(t)]);
            return p.x.toFixed(1)+","+p.y.toFixed(1);
          }).join(" ")} />)}
        {edges.map(e => {
          const a = points[e.source], b = points[e.target];
          const active = edge ? edge === e : e.source === selected || e.target === selected;
          // The checkout and the published revision share an ancestor. Bend the long
          // ancestry link around the shorter comparison link when viewed head-on.
          const controlX = (a.x + b.x) / 2 - (b.y - a.y) * .19;
          const controlY = (a.y + b.y) / 2 + (b.x - a.x) * .19;
          const segment = e.source === "baseline" && e.target === "copy"
            ? `Q ${controlX} ${controlY} ${b.x} ${b.y}` : `L ${b.x} ${b.y}`;
          const path = `M ${a.x} ${a.y} ${segment}`;
          return <g key={e.source+e.target}>
            <path d={path} fill="none" stroke={hues[e.status]}
              strokeWidth={active ? 2.6 : 1.3} opacity={active ? 1 : edge ? .24 : .48}
              strokeDasharray={e.status === "older" ? "8 5" : e.status === "proposed" ? "2 6" : undefined}/>
            <path className="ha-edge-hit" d={path} fill="none" stroke="transparent" strokeWidth="12" onClick={() => onEdge(e)}><title>{e.label}</title></path>
          </g>;
        })}
      </svg>
      {nodes.length === 0 && <div className="ha-empty"><p>All source groups are hidden.</p><button type="button" onClick={layers.showAll}>Show all groups</button></div>}
      {nodes.map(n => {
        const p = points[n.id];
        return <button type="button" key={n.id} data-status={nodeStatus(n.id)} data-repo={n.repository} data-hub={n.id === "release"}
          className="ha-node" aria-label={n.title} aria-pressed={marked(n.id)} onClick={() => onNode(n.id)}
          style={{ left: p.x, top: p.y, zIndex: marked(n.id) ? 12 : Math.round(p.depth*3)+6 }}>
          <i className="ha-orb" style={{ transform: "scale("+p.scale+")" }} />
          <span>{n.title}{n.repository && <small>{n.id === "copy" ? "Stale · " : ""}{n.repository}</small>}</span>
        </button>;
      })}
    </div>
    <div className="ha-tools"><span>Drag to orbit <b>·</b> Select a source or line</span><div>
      <button type="button" aria-label="Rotate map" onClick={() => setAngle(a => ({ ...a, yaw: a.yaw + Math.PI/7 }))}>↻ Rotate</button>
      <button type="button" onClick={() => setAngle(origin)}>Reset view</button>
    </div></div>
    <div className="ha-legend">{Object.entries(statusLabels).map(([id,label]) => <span key={id} data-status={id}><i/>{label}</span>)}</div>
  </div>;
}

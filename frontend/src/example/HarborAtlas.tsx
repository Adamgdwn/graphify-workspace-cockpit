import { useEffect, useRef, useState } from "react";
import { HarborOrbit } from "./HarborOrbit";
import { useHarborLayers } from "./useHarborLayers";
import { DataSource } from "../components/GuideNav";
import { checkoutComparison, nodeStatus, planTrace, sourceText, statusLabels, trail, type Connection, type RecordNode } from "./harbor";
import "./harbor.css";

const questions = [
  { label: "What shipped?", target: "release", source: "test" },
  { label: "Which desk sheet was retired?", target: "older", source: "release" },
  { label: "Was the alert sent?", target: "proposal", source: "release" },
];

function sourceBlocks(node: RecordNode) {
  return sourceText(node).trim().split(/\r?\n\s*\r?\n/).slice(1);
}

function SourceTable({ block }: { block: string }) {
  const rows = block.split(/\r?\n/).map(row => row.trim().slice(1, -1).split("|").map(cell => cell.trim()));
  return <table className="ha-compare" aria-label="Kiosk and published revisions">
    <thead><tr>{rows[0].map(cell => <th key={cell} scope="col">{cell}</th>)}</tr></thead>
    <tbody>{rows.slice(2).map(([label, ...values]) => <tr key={label}>
      <th scope="row">{label}</th>{values.map((value, i) => <td key={i}>{value}</td>)}
    </tr>)}</tbody>
  </table>;
}

const comparisonTable = sourceBlocks(checkoutComparison).find(block => block.startsWith("|"))!;

function SourceReader({ node, close }: { node: RecordNode; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);
  const paragraphs = sourceBlocks(node);
  return <dialog ref={dialog} className="ha-reader" aria-labelledby="ha-source-title" onCancel={close}
    onClick={e => { if (e.target === e.currentTarget) close(); }}>
    <article><div className="ha-reader-head"><span className="ha-kicker">Example source</span><button type="button" onClick={close}>Close ×</button></div>
      <h2 id="ha-source-title">{node.title}</h2><code>{node.document.slice(7)}</code>
      {paragraphs.map((p,i) => p.startsWith("## ") ? <h3 key={i}>{p.slice(3)}</h3>
        : p.startsWith("|") ? <SourceTable key={i} block={p}/> : <p key={i}>{p}</p>)}
    </article>
  </dialog>;
}

export default function HarborAtlas({ initial, target, onBack, backLabel = "Search results" }: { initial?: string; target?: string; onBack?: () => void; backLabel?: string }) {
  const [manualSelection, setSelection] = useState<string | Connection>(() =>
    trail.edges.find(e => e.source === initial && e.target === target) ??
    trail.nodes.find(n => n.id === initial)?.id ?? "plan");
  const [step, setStep] = useState<number | null>(null);
  const selection = step === null ? manualSelection : planTrace[step];
  const layers = useHarborLayers(initial ? manualSelection : undefined);
  const visible = layers.visible(selection);
  const [reading, setReading] = useState<RecordNode | null>(null);
  const inspector = useRef<HTMLElement>(null);
  useEffect(() => {
    if (initial && !onBack && window.matchMedia("(max-width: 760px)").matches) {
      inspector.current?.scrollIntoView({ block: "start" });
    }
  }, [initial, onBack]);
  const edge = visible && typeof selection !== "string" ? selection : null;
  const node = visible ? trail.nodes.find(n => n.id === selection) : undefined;
  function showInspector() {
    if (window.matchMedia("(max-width: 760px)").matches) inspector.current?.scrollIntoView({ block: "start" });
  }
  function inspect(value: string | Connection) {
    layers.reveal(value);
    setStep(null);
    setSelection(value);
    showInspector();
  }
  function traceStep(index: number) {
    layers.reveal(planTrace[index]);
    setStep(index);
  }
  const connections = node ? trail.edges.filter(e => layers.visible(e) && (e.source === node.id || e.target === node.id)) : [];
  const endpoint = (id: string) => trail.nodes.find(n => n.id === id)!;
  return <section className={"harbor-atlas"+(onBack ? " ha-embedded" : "")} aria-label="Document evidence map">
    <div className="ha-wrap">
      {!onBack && <div className="guide-map-tools"><DataSource example view="map"/></div>}
      {onBack && <button type="button" className="ha-back" onClick={onBack}>← {backLabel}</button>}
      <div className="ha-hero"><div className="ha-kicker"><i/>Fictional workspace <b>/</b> Harbor operations</div>
        <h1>The North Pier timetable</h1>
        <p>The first departure moved from <strong>07:10</strong> to <strong>07:40</strong>. Trace the change from <strong>harbor-feed</strong> into <strong>pier-board</strong> and find the kiosk that missed it.</p>
        <div className="ha-start">
          <button type="button" className="ha-follow" onClick={() => { traceStep(0); showInspector(); }}>Follow the plan <span aria-hidden="true">→</span></button>
          <button type="button" className="ha-stale" onClick={() => inspect(planTrace[planTrace.length - 1])}>Spot the stale checkout</button>
        </div>
      </div>
      <div className="ha-layout">
        <HarborOrbit layers={layers} selected={node?.id ?? null} edge={edge} onNode={inspect} onEdge={inspect}/>
        <aside className="ha-inspector" ref={inspector} aria-label="Evidence inspector">
          <div className="ha-panel-title">Evidence inspector</div>
          {step !== null && visible && <div className="ha-stepper" aria-label="Plan trace">
            <span aria-live="polite">Plan trace · {step + 1} of {planTrace.length}</span>
            <div><button type="button" disabled={step === 0} onClick={() => traceStep(step - 1)}>Previous</button>
            {step + 1 < planTrace.length
              ? <button type="button" onClick={() => traceStep(step + 1)}>Next →</button>
              : <button type="button" onClick={() => inspect(planTrace[step].target)}>Finish trace</button>}
            </div>
          </div>}
          <div aria-live="polite" aria-atomic="true">
            {!visible && <p>Select a visible source or turn its group back on to see evidence.</p>}
            {node && <><div className="ha-type" data-status={nodeStatus(node.id)}><i/>{node.kind}{node.repository && " · " + node.repository}</div>
              <h2>{node.title}</h2><p className="ha-detail">{node.detail}</p>
              <button type="button" className="ha-read" onClick={() => setReading(node)}>Read source <span aria-hidden="true">↗</span></button>
            </>}
            {edge && <><div className="ha-type" data-status={edge.status}><i/>{statusLabels[edge.status]}</div>
              <h2>{edge.label}</h2><p className="ha-detail">{edge.evidence}</p>
            </>}
          </div>
          {(node?.id === "copy" || node?.id === "comparison" || edge?.source === "comparison" && edge.target === "copy")
            && <SourceTable block={comparisonTable}/>}
          {visible && <div className="ha-section-label">{edge ? "Check the two sources" : "Connected sources"}</div>}
          {node && <ul className="ha-connections">{connections.map(e => {
            const other = endpoint(e.source === node.id ? e.target : e.source);
            return <li key={other.id}><button type="button" data-status={e.status} onClick={() => inspect(e)}>
              <i aria-hidden="true"/><span>{other.title}</span><span className="ha-arrow" aria-hidden="true">→</span>
            </button></li>;
          })}</ul>}
          {edge && <ul className="ha-connections">{[endpoint(edge.source),endpoint(edge.target)].map(n => <li key={n.id}>
            <button type="button" data-status={nodeStatus(n.id)} onClick={() => setReading(n)}>
              <i aria-hidden="true"/><span>{n.title}{n.repository && <small className="ha-source-repo">{n.repository}</small>}</span><span className="ha-arrow" aria-hidden="true">↗</span>
            </button></li>)}</ul>}
        </aside>
        <div className="ha-questions"><span>Trace a question</span><div>{questions.map(q => {
        const match = trail.edges.find(e => e.source === q.source && e.target === q.target)!;
        return <button type="button" key={q.target} aria-pressed={edge === match} data-status={match.status} onClick={() => inspect(match)}><i/>{q.label} <span aria-hidden="true">→</span></button>;
        })}</div></div>
      </div>
    </div>
    {reading && <SourceReader node={reading} close={() => setReading(null)}/>}
  </section>;
}

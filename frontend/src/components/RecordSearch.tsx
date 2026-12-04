import { useEffect, useState } from "react";
import { apiErrorMessage, apiFetch } from "../api/client";
import { trail } from "../example/harbor";
import type { DecisionRecord } from "../tabs/Decisions";
import type { Recommendation } from "../tabs/Recommendations";
import type { ActiveCockpitContext } from "../domain/cockpitContext";
import { DataSource } from "./GuideNav";
import { personalWorkspace } from "../config";

type Kind = "Decision" | "Recommendation";
interface SearchRecord {
  kind: Kind; id: string; title: string; status: string; summary: string;
  detail: string; evidence: string[];
}
const examples: SearchRecord[] = trail.nodes.filter(node => node.id === "decision" || node.id === "proposal").map(node => ({
  kind: node.id === "decision" ? "Decision" : "Recommendation", id: node.id, title: node.title,
  status: node.id === "decision" ? "Approved" : "Draft proposal", summary: node.detail,
  detail: node.document, evidence: [],
}));

async function readRecords<T>(path: string, signal: AbortSignal): Promise<T[]> {
  const response = await apiFetch(path, { signal });
  if (!response.ok) throw new Error(await apiErrorMessage(response));
  const data = await response.json();
  if (!Array.isArray(data)) throw new Error("Unexpected response from the workspace.");
  return data;
}

async function workspaceRecords(kind: Kind, signal: AbortSignal): Promise<SearchRecord[]> {
  if (kind === "Decision") {
    const rows = await readRecords<DecisionRecord>("/decisions", signal);
    return rows.map(d => ({ kind, id: d.id, title: d.label || d.target_id, status: [d.classification, d.status].join(" · "),
      summary: d.rationale, detail: d.target_id, evidence: [] }));
  }
  const rows = await readRecords<Recommendation>("/recommendations", signal);
  return rows.map(r => ({ kind, id: r.id, title: r.title, status: r.status, summary: r.summary,
    detail: r.proposed_action, evidence: r.evidence ?? [] }));
}

export default function RecordSearch({ example, onEvidenceNavigate }: {
  example: boolean; onEvidenceNavigate?: (context: ActiveCockpitContext) => void;
}) {
  const [query, setQuery] = useState<string>(history.state?.recordQuery ?? "");
  const [kind, setKind] = useState<Kind | "All">(history.state?.recordKind ?? "All");
  const [records, setRecords] = useState<SearchRecord[]>(example ? examples : []);
  const [loading, setLoading] = useState(!example);
  const [errors, setErrors] = useState<string[]>([]);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    history.replaceState({ ...history.state, recordQuery: query, recordKind: kind }, "");
  }, [query, kind]);

  useEffect(() => {
    if (example) return;
    const controller = new AbortController();
    const kinds: Kind[] = ["Decision", "Recommendation"];
    setLoading(true);
    setErrors([]);
    Promise.allSettled(kinds.map(k => workspaceRecords(k, controller.signal))).then(results => {
      if (controller.signal.aborted) return;
      setRecords(results.flatMap(result => result.status === "fulfilled" ? result.value : []));
      setErrors(results.flatMap((result, i) => result.status === "rejected" ?
        [kinds[i] + " records could not be loaded. " + result.reason.message] : []));
      setLoading(false);
    });
    return () => controller.abort();
  }, [attempt, example]);

  const terms = query.trim().toLowerCase().split(/\s+/);
  const matches = records.filter(record => {
    if (kind !== "All" && kind !== record.kind) return false;
    const text = [record.kind, record.title, record.status, record.summary, record.detail, ...record.evidence].join(" ").toLowerCase();
    return terms.every(term => text.includes(term));
  });
  return <section className="record-search" aria-labelledby="record-heading">
    <DataSource example={example} view="search"/>
    <header><h1 id="record-heading">Decisions and recommendations</h1>
      <p>{example ? "Search the fictional Harbor records. Open a result on the map to read its source." :
        "Search decisions and recommendations already saved on this computer. Select a record type or enter words from its title, rationale or evidence."}</p></header>
    <label>Search records<input type="search" value={query} onChange={e => setQuery(e.target.value)}
      placeholder={example ? "Try departure or rider alert" : "Enter a project, decision or action"} /></label>
    <div className="record-filters" role="group" aria-label="Record type">
      {(["All", "Decision", "Recommendation"] as const).map(type =>
        <button key={type} type="button" aria-pressed={kind === type} onClick={() => setKind(type)}>{type === "All" ? type : type + "s"}</button>)}
    </div>
    {errors.length > 0 && <div role="alert">{errors.map(error => <p key={error}>{error}</p>)}<button type="button" onClick={() => setAttempt(i => i+1)}>Retry loading records</button></div>}
    <p role="status" className="record-count">{loading ? "Reading saved records…" : matches.length ? matches.length + (matches.length === 1 ? " record" : " records") :
      errors.length ? "No matches in the available records." : records.length ? "No matches. Try another word or record type." : "No decisions or recommendations saved yet."}</p>
    {!example && !loading && !errors.length && !records.length && <p>
      <a href="#decisions">Open Decisions</a> to record a choice.
      {!personalWorkspace && <> See a decision and its source in <a href="#harbor-search">the Harbor example</a>.</>}
    </p>}
    {!loading && <ul>{matches.map(record => <li key={record.kind + record.id}>
      <small>{record.kind} · {record.status}</small><h2>{record.title}</h2><p>{record.summary}</p>
      {example ? <a href={"#explore/" + record.id}>View source on map</a> :
        <details><summary>Record details</summary>
          {record.detail && <p><strong>{record.kind === "Decision" ? "Project area" : "Proposed action"}</strong> · {record.detail}</p>}
          {record.evidence.map((node, i) => <p key={i}><button type="button" className="documents-map-button" onClick={() => onEvidenceNavigate?.({
            kind: "node", source: "recommendations", nodeId: node, label: node, anchors: record.evidence.filter(other => node !== other),
          })}>Find {node} on map</button></p>)}
          <p><a href={record.kind === "Decision" ? "#decisions" : "#recommendations"}>{record.kind === "Decision" ? "Open decision history" : "Open recommendations"}</a></p>
        </details>}
    </li>)}</ul>}
    {!example && <p>Looking for a file? <a href="#documents">Search document names and folders</a>.</p>}
  </section>;
}

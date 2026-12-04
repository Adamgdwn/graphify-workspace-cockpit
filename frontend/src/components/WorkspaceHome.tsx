import { useEffect, useState } from "react";
import { apiErrorMessage, apiFetch } from "../api/client";
import DocumentEvidence from "./DocumentEvidence";

type SavedMap = { handle: string; title: string };

export default function WorkspaceHome({ overview }: { overview: boolean }) {
  const [maps, setMaps] = useState<SavedMap[] | null>(null);
  const [path, setPath] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      const response = await apiFetch("/api/documents/maps", { signal: controller.signal });
      if (!response.ok) throw new Error(await apiErrorMessage(response, "Could not read your saved maps."));
      const saved: SavedMap[] = await response.json();
      if (!controller.signal.aborted) setMaps(saved);
    }
    load().catch(e => { if (!controller.signal.aborted) setError(e.message || "Could not read your saved maps."); });
    return () => controller.abort();
  }, [attempt]);

  const selected = path[path.length - 1] ?? maps?.[0]?.handle;
  return <main className={"workspace-home" + (overview ? "" : " workspace-map-only")}>
    {overview && <section className="workspace-guide" aria-labelledby="workspace-heading">
      <h1 id="workspace-heading">My workspace</h1>
      <p>Choose a document on the map to see what it supports and open its source.</p>
      <a className="guide-primary" href="#documents">Find a document <span aria-hidden="true">→</span></a>
      <ul className="workspace-links">
        <li><a href="#changes">What changed since the last scan?</a><p>See which folders and files appeared, changed or went missing.</p></li>
        <li><a href="#findings">Review working copies</a><p>Compare older folders, source changes and commits that need attention.</p></li>
        <li><a href="#search">Find decisions and recommendations</a><p>Look up a saved choice or a proposed action.</p></li>
      </ul>
      <div className="workspace-setup"><a href="#scope">Choose code folders</a><a href="#map">Open code map</a><a href="#first-project">Set up a document folder</a></div>
    </section>}
    <section className="workspace-trails" aria-label="Saved evidence maps">
      {overview ? <h2>Evidence map</h2> : <h1>Evidence map</h1>}
      {maps && maps.length > 0 && <div className="workspace-map-choice">
        <label>Saved map <select value={selected} onChange={e => setPath([e.target.value])}>
          {maps.map(m => <option key={m.handle} value={m.handle}>{m.title}</option>)}
        </select></label>
        {overview && <a href="#evidence">Expand map →</a>}
      </div>}
      {error ? <div role="alert">{error} <button type="button" onClick={() => { setError(""); setAttempt(n => n + 1); }}>Try again</button></div>
        : !maps ? <p role="status">Reading your saved maps…</p>
        : !maps.length && <p>No saved document maps in this listing. <a href="#documents">Find a document</a> or <a href="#first-project">set up a document folder</a>.</p>}
      {selected && <DocumentEvidence key={selected} handle={selected}
        onRelated={handle => setPath(current => [...(current.length ? current : [selected]), handle])}
        onPrevious={path.length > 1 ? () => setPath(current => current.slice(0, -1)) : undefined}/>}
    </section>
  </main>;
}

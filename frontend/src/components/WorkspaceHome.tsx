import { useEffect, useState } from "react";
import { apiErrorMessage, apiFetch } from "../api/client";
import DocumentEvidence from "./DocumentEvidence";

// Saved evidence maps (#evidence): the owner's checked document trails from the local document-evidence.json.

type SavedMap = { handle: string; title: string };

export default function WorkspaceHome() {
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
  return <main className="workspace-home workspace-map-only">
    <section className="workspace-trails" aria-label="Saved evidence maps">
      <h1>Evidence maps</h1>
      <p className="workspace-trails-intro">Documents you connected to their evidence by hand, in your local document-evidence.json.</p>
      {maps && maps.length > 0 && <div className="workspace-map-choice">
        <label>Saved map <select value={selected} onChange={e => setPath([e.target.value])}>
          {maps.map(m => <option key={m.handle} value={m.handle}>{m.title}</option>)}
        </select></label>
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

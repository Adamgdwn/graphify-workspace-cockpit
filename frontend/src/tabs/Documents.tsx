import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { apiErrorMessage, apiFetch } from "../api/client";
import { WorkingStatus } from "../components/WorkingStatus";
import { personalWorkspace } from "../config";

const DocumentEvidence = lazy(() => import("../components/DocumentEvidence"));
const DocumentChanges = lazy(() => import("../components/DocumentChanges"));

interface DocumentItem {
  handle: string;
  note: string | null;
}

interface DocumentsResponse {
  status: "ok" | "nothing_found" | "not_indexed";
  items: DocumentItem[];
  total: number;
  truncated: boolean;
  freshness: string[];
  notes: string[];
}

interface DocumentSearch {
  text: string;
  root: string;
}

function isDocumentItem(value: unknown): value is DocumentItem {
  if (!value || typeof value !== "object") return false;
  const item = value as Partial<DocumentItem>;
  return typeof item.handle === "string" && (item.note === null || typeof item.note === "string");
}

function isStringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

function readResponse(value: unknown): DocumentsResponse {
  if (!value || typeof value !== "object") throw new Error("Invalid document search response. Try again.");
  const response = value as Partial<DocumentsResponse>;
  const validStatus = response.status === "ok" || response.status === "nothing_found" || response.status === "not_indexed";
  if (!validStatus || !Array.isArray(response.items) || !response.items.every(isDocumentItem)
      || typeof response.total !== "number" || !Number.isInteger(response.total) || response.total < 0
      || typeof response.truncated !== "boolean" || !isStringList(response.freshness) || !isStringList(response.notes)) {
    throw new Error("Invalid document search response. Try again.");
  }
  return response as DocumentsResponse;
}

export function Documents() {
  const route = window.location.hash;
  if (route === "#changes" || route === "#scan-example") {
    return <Suspense fallback={<p role="status">Loading scan changes…</p>}>
      <DocumentChanges example={route === "#scan-example"} />
    </Suspense>;
  }
  return <DocumentSearchPane />;
}

function DocumentSearchPane() {
  const [text, setText] = useState("");
  const [root, setRoot] = useState("");
  const [limit, setLimit] = useState(20);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [response, setResponse] = useState<DocumentsResponse | null>(null);
  const [search, setSearch] = useState<DocumentSearch | null>(null);
  const [trailPath, setTrailPath] = useState<string[]>([]);
  const selected = trailPath[trailPath.length - 1];
  const requestRef = useRef<AbortController | null>(null);

  useEffect(() => () => requestRef.current?.abort(), []);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const query = { text: text.trim(), root: root.trim() };
    if (!query.text || requestRef.current) return;
    const controller = new AbortController();
    requestRef.current = controller;
    setSearch(query);
    setLoading(true);
    setError(null);
    setResponse(null);
    setTrailPath([]);
    try {
      const result = await apiFetch("/api/graph/query", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tool: "search", kind: "business", text: query.text, limit, ...(query.root ? { repo: query.root } : {}) }),
        signal: controller.signal,
      });
      if (!result.ok) throw new Error(await apiErrorMessage(result, "Document search failed. Try again."));
      const answer = readResponse(await result.json());
      if (!controller.signal.aborted) setResponse(answer);
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : "Document search failed. Try again.");
    } finally {
      if (!controller.signal.aborted) setLoading(false);
      if (requestRef.current === controller) requestRef.current = null;
    }
  }

  return (
    <div className="documents-pane">
      <h2 className="documents-heading">Documents</h2>
      <p className="documents-description" id="documents-description">
        Search document names and folders in this computer's last listing. File contents are not read or downloaded.
      </p>
      <p><a className="example-map-link" href="#changes">What changed since the last scan?</a></p>
      <details className="first-project-help" open={window.location.hash === "#first-project" || undefined}>
        <summary>Set up my project</summary>
        <p>Start with the folder that holds one plan you know by name.</p>
        <ol>
          <li>Open <code>workspace/state/working-copy-roots.json</code> in your Graphify install. Add the folder to <code>roots</code> with a unique label and mode <code>metadata</code>. Keep existing entries.</li>
          <li>From the Graphify folder, use its backend Python to run <code>python -m backend.lookup documents scan --verify</code>.</li>
          <li>Search for the filename below and choose <strong>View in 3D map</strong>. Add a checked reference to your local <code>document-evidence.json</code> to connect the plan to a release.</li>
        </ol>
        <p><a href="https://github.com/Adamgdwn/graphify-workspace-cockpit#your-first-project" target="_blank" rel="noopener noreferrer">Your first project in the README</a> has examples and commands for each platform. To map code folders, open <a href="#scope">Workspace Scope</a>.</p>
      </details>
      <form onSubmit={submit} aria-describedby="documents-description">
        <fieldset className="documents-form" disabled={loading}>
          <legend className="documents-legend">Search documents</legend>
          <label className="documents-query" htmlFor="documents-text">
            Document name or folder
            <input id="documents-text" type="search" value={text} onChange={(e) => setText(e.target.value)}
              maxLength={500} required placeholder="e.g. proposal" />
          </label>
          <label htmlFor="documents-root">
            Root label (optional)
            <input id="documents-root" value={root} onChange={(e) => setRoot(e.target.value)}
              maxLength={500} placeholder="All listed roots" aria-describedby="documents-root-hint" />
          </label>
          <label htmlFor="documents-limit">
            Result limit
            <select id="documents-limit" value={limit} onChange={(e) => setLimit(Number(e.target.value))}>
              <option value={20}>20</option>
              <option value={50}>50</option>
              <option value={100}>100</option>
            </select>
          </label>
          <button className="documents-submit" type="submit" disabled={!text.trim() || loading}>
            {loading ? "Searching…" : "Search"}
          </button>
        </fieldset>
        <p className="documents-hint" id="documents-root-hint">Use the exact root label from a listing, or leave it blank to search all listed roots.</p>
      </form>

      <section className="documents-results" aria-label="Document search results" aria-busy={loading}>
        {loading && <WorkingStatus label="Searching document names" detail="Reading the last listing on this computer" />}
        {error && <p className="documents-error" role="alert">{error}</p>}
        {!search && <p className="documents-state">Enter a document name or folder, or <a className="example-map-link" href={personalWorkspace ? "#evidence" : "#explore"}>
          {personalWorkspace ? "open your saved evidence maps" : "explore the Harbor example map"}</a>.</p>}
        {response && search && !selected && <DocumentResults response={response} search={search} onMap={handle => setTrailPath([handle])} />}
        {selected && <Suspense fallback={<p role="status">Loading evidence map…</p>}>
          <DocumentEvidence key={selected} handle={selected} onBack={() => setTrailPath([])}
            onRelated={handle => setTrailPath(path => [...path, handle])}
            onPrevious={trailPath.length > 1 ? () => setTrailPath(path => path.slice(0, -1)) : undefined} />
        </Suspense>}
      </section>
    </div>
  );
}

function DocumentResults({ response, search, onMap }: {
  response: DocumentsResponse; search: DocumentSearch; onMap: (handle: string) => void;
}) {
  // not_indexed also means an unknown root; keep that distinct from a missing listing.
  const noListing = response.status === "not_indexed"
    && response.notes.some((note) => note.startsWith("no business document listing yet"));

  return (
    <>
      <h3 className="documents-results-heading">Results for “{search.text}”{search.root ? ` in ${search.root}` : ""}</h3>
      <div role="status" aria-live="polite">
        {response.status === "ok" && <p className="documents-state">Showing {response.items.length} of {response.total} returned matches.</p>}
        {response.status === "nothing_found" && <p className="documents-state">No matching documents in the listing. Try another name, folder or root label.</p>}
        {noListing && (
          <p className="documents-state">No document listing yet. Open <strong>Set up my project</strong> above to configure a folder and run its verified scan.</p>
        )}
        {response.status === "not_indexed" && !noListing && (
          <p className="documents-state">Document listing unavailable for this search. Check the root label and the notes below.</p>
        )}
        {response.truncated && <p className="documents-state">Results shortened to fit the response budget. Narrow the search or root filter.</p>}
      </div>

      {response.items.length > 0 && (
        <ul className="documents-list">
          {response.items.map((item) => (
            <li className="documents-item" key={item.handle}>
              <code className="documents-handle">{item.handle}</code>
              {item.note?.includes("cloud-only") && <span className="documents-cloud">Cloud-only · not on this computer</span>}
              {item.note && <p className="documents-note">{item.note}</p>}
              <button type="button" className="documents-map-button" onClick={() => onMap(item.handle)}>
                View in 3D map
              </button>
            </li>
          ))}
        </ul>
      )}
      {response.notes.length > 0 && (
        <div className="documents-context">
          <h4>Search notes</h4>
          <ul>{response.notes.map((note, i) => <li key={i}>{note}</li>)}</ul>
        </div>
      )}
      {response.freshness.length > 0 && (
        <div className="documents-context">
          <h4>Listing freshness</h4>
          <ul>{response.freshness.map((note, i) => <li key={i}>{note}</li>)}</ul>
        </div>
      )}
    </>
  );
}

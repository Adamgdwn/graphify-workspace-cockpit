import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from "react";
import { apiErrorMessage, apiFetch } from "../api/client";
import type { ActiveCockpitContext } from "../domain/cockpitContext";
import "./search.css";

const DocumentEvidence = lazy(() => import("./DocumentEvidence"));

// One search box for the owner (#search/<words>). It sends the agents' lookup `search` twice through
// /api/graph/query: once over the indexed projects (code, docs, headings) and once over the business
// document listing (names and folders, then the text of documents on this computer), and shows the two answers as two groups.

interface Item { handle: string; symbol: string | null; kind: string | null; note: string | null }
interface Answer {
  status: "ok" | "nothing_found" | "not_indexed" | "ambiguous";
  items: Item[]; total: number; truncated: boolean; freshness: string[]; notes: string[];
}
type Group = { answer: Answer } | { error: string };

const LIMIT = 25;
const BUDGET = 4000;  // a person reads more than an agent; same idea as Ask's budget

function queryFromHash(): string {
  const [, ...rest] = window.location.hash.slice(1).split("/");
  try { return decodeURIComponent(rest.join("/")); } catch { return ""; }
}

async function lookup(text: string, kind: "business" | null, signal: AbortSignal): Promise<Answer> {
  const response = await apiFetch("/api/graph/query", {
    method: "POST", headers: { "Content-Type": "application/json" }, signal,
    body: JSON.stringify({ tool: "search", text, limit: LIMIT, budget: BUDGET, ...(kind ? { kind } : {}) }),
  });
  if (!response.ok) throw new Error(await apiErrorMessage(response, "Search failed. Try again."));
  return response.json();
}

function settle(result: PromiseSettledResult<Answer>): Group {
  return result.status === "fulfilled" ? { answer: result.value }
    : { error: result.reason instanceof Error ? result.reason.message : String(result.reason) };
}

/** repo:path:line → its parts; a business handle is root:path. */
function splitHandle(handle: string): { repo: string; path: string; line: string | null } {
  const match = /^([^:]+):(.*?)(?::(\d+)(?:-\d+)?)?$/.exec(handle);
  return match ? { repo: match[1], path: match[2], line: match[3] ?? null } : { repo: "", path: handle, line: null };
}

function lastParts(path: string, n = 2): string {
  const parts = path.split("/").filter(Boolean);
  return parts.length > n ? "…/" + parts.slice(-n).join("/") : path;
}

export default function Search({ onEvidenceNavigate }: { onEvidenceNavigate?: (context: ActiveCockpitContext) => void }) {
  const [text, setText] = useState(queryFromHash);
  const [query, setQuery] = useState(queryFromHash);
  const [projects, setProjects] = useState<Group | null>(null);
  const [documents, setDocuments] = useState<Group | null>(null);
  const [trail, setTrail] = useState<string[]>([]);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => { if (!query) input.current?.focus(); }, [query]);

  // A link to another #search/<words> while this screen is open starts that search.
  useEffect(() => {
    function follow() {
      const words = queryFromHash();
      setText(words);
      setQuery(words);
      setTrail([]);
    }
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);

  useEffect(() => {
    if (!query) return;
    const controller = new AbortController();
    setProjects(null);
    setDocuments(null);
    setTrail([]);
    Promise.allSettled([lookup(query, null, controller.signal), lookup(query, "business", controller.signal)]).then(([p, d]) => {
      if (controller.signal.aborted) return;
      setProjects(settle(p));
      setDocuments(settle(d));
    });
    return () => controller.abort();
  }, [query]);

  function submit(event: FormEvent) {
    event.preventDefault();
    const words = text.trim();
    if (!words) return;
    window.history.replaceState(null, "", "#search/" + encodeURIComponent(words));
    setQuery(words);
  }

  const opened = trail[trail.length - 1];
  return <div className="gf-page search-page">
    <div className="gf-page-head"><div>
      <h1>Search</h1>
      <p>One search over your indexed projects (files, functions, headings) and your documents (names and folders first, then the text of documents on this computer).</p>
    </div></div>
    <form role="search" onSubmit={submit}>
      <label className="gf-label" htmlFor="search-text">Search projects and documents</label>
      <div className="search-row">
        <input id="search-text" ref={input} className="gf-input" type="search" value={text} maxLength={500}
          onChange={e => setText(e.target.value)} placeholder="A file, function, heading or document name" />
        <button className="gf-btn gf-btn-primary" type="submit" disabled={!text.trim()}>Search</button>
      </div>
    </form>

    {opened ? <Suspense fallback={<p role="status">Opening evidence map…</p>}>
      <DocumentEvidence key={opened} handle={opened} onBack={() => setTrail([])} backLabel="Search results"
        onRelated={handle => setTrail(path => [...path, handle])}
        onPrevious={trail.length > 1 ? () => setTrail(path => path.slice(0, -1)) : undefined} />
    </Suspense> : query && <div className="search-groups">
      <ResultGroup title="In your projects" group={projects} loading="Searching the project index…"
        empty="No file, function or heading in the indexed projects matches."
        renderItem={item => {
          const { repo, path, line } = splitHandle(item.handle);
          return <>
            <a className="search-name" title="What it calls and what calls it" href={"#ask/explain/" + encodeURIComponent(item.handle)}>
              {item.symbol || lastParts(path, 1)}
            </a>
            {item.kind && <span className="gf-chip" data-tone="muted">{item.kind}</span>}
            <button type="button" className="search-map" title="Show it on the code map when its folder is on the map"
              onClick={() => onEvidenceNavigate?.({ kind: "node", source: "ask", nodeId: item.handle, label: item.symbol || path, anchors: [] })}>
              Show on map
            </button>
            <span className="search-where gf-mono" title={item.handle}>{repo} · {lastParts(path)}{line ? `:${line}` : ""}</span>
          </>;
        }} />
      <ResultGroup title="Document files" group={documents} loading="Searching document names…"
        empty="No document name or folder in the listing matches."
        renderItem={item => {
          const { repo, path } = splitHandle(item.handle);
          return <>
            <button type="button" className="search-name" title="Open its evidence map" onClick={() => setTrail([item.handle])}>
              {lastParts(path, 1)}
            </button>
            <span className="search-where gf-mono" title={item.handle}>{repo} · {lastParts(path)}</span>
            {item.note && <span className="search-note">{item.note}</span>}
          </>;
        }} />
      <p className="search-also">
        Looking for something else? <a href="#records">Search saved decisions and recommendations →</a>{" "}
        <a href="#ask">Trace how two names connect →</a>
      </p>
    </div>}
  </div>;
}

function ResultGroup({ title, group, loading, empty, renderItem }: {
  title: string; group: Group | null; loading: string; empty: string; renderItem: (item: Item) => React.ReactNode;
}) {
  const answer = group && "answer" in group ? group.answer : null;
  const more = answer && answer.notes.some(n => n.includes("raise the limit"));
  // The projects search notes how many documents also match; this page already shows them.
  const notes = answer?.notes.filter(n => !n.includes("raise the limit") && !n.includes("search again with kind business")) ?? [];
  return <section className="gf-panel" aria-label={title} aria-busy={!group}>
    <div className="gf-panel-head">
      <h2 className="gf-panel-title">{title}</h2>
      {answer && answer.items.length > 0 && <span className="search-count">
        {answer.items.length}{more ? "+ (add words to narrow)" : answer.total > answer.items.length ? ` of ${answer.total}` : ""}
      </span>}
    </div>
    <div className="gf-panel-body">
      {!group ? <p className="search-state" role="status">{loading}</p>
        : "error" in group ? <p className="gf-message" data-tone="danger">{group.error}</p>
        : answer!.status === "not_indexed" ? <p className="search-state">{answer!.notes.join(" ") || "Nothing is indexed here yet."}</p>
        : !answer!.items.length ? <p className="search-state">{empty}</p>
        : <ul className="search-list">{answer!.items.map(item => <li key={item.handle}>{renderItem(item)}</li>)}</ul>}
      {answer && (notes.length > 0 || answer.freshness.length > 0) && <details className="gf-details search-about">
        <summary>About these results</summary>
        {[...notes, ...answer.freshness].map((line, i) => <p key={i}>{line}</p>)}
      </details>}
    </div>
  </section>;
}

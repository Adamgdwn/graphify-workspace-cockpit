import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { apiErrorMessage, apiFetch } from "../api/client";
import { loadProgress, type Progress } from "../domain/progress";
import { daysSince, isStaleScan, STALE_SCAN_DAYS } from "../domain/scanAge";
import { loadWaste, type WasteList } from "../domain/waste";
import { attentionGroups, loadWorkingCopies } from "../domain/workingCopies";
import "./home.css";

// The owner's home: what Graphify is for, one search box, and the two jobs it does for the owner
// (overlaps and gaps between projects, clean-up of waste and stale copies), each with its count and one link.

type Loaded<T> = { data: T } | { error: string } | null;

interface PairRow { a: string; b: string; detected: "copied" | "same_project" | "separate"; overlaps: number; decided: number }
interface CopySummary { attention: number; diverged: number; scannedAt: string | null; scanned: boolean }
interface ScanSummary { current: string | null; previous: string | null; total: number }


function useLoad<T>(load: (signal: AbortSignal) => Promise<T>): Loaded<T> {
  const [state, setState] = useState<Loaded<T>>(null);
  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal)
      .then(data => { if (!controller.signal.aborted) setState({ data }); })
      .catch(e => { if (!controller.signal.aborted) setState({ error: e instanceof Error ? e.message : String(e) }); });
    return () => controller.abort();
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps -- load once per visit
  return state;
}

async function readJson<T>(path: string, signal: AbortSignal, fallback: string): Promise<T> {
  const response = await apiFetch(path, { signal });
  if (!response.ok) throw new Error(await apiErrorMessage(response, fallback));
  return response.json();
}

async function loadPairs(signal: AbortSignal): Promise<PairRow[]> {
  return (await readJson<{ pairs: PairRow[] }>("/pairs", signal, "Could not list the project pairs.")).pairs;
}

async function loadCopies(): Promise<CopySummary> {
  const report = await loadWorkingCopies();
  const groups = attentionGroups(report);
  return {
    attention: groups.length,
    diverged: groups.filter(g => g.status === "diverged").length,
    scannedAt: report.scanned_at ?? null,
    scanned: report.status === "ok",
  };
}

async function loadScan(signal: AbortSignal): Promise<ScanSummary> {
  const report = await readJson<{ roots: { current: string; previous: string | null }[]; total: number }>(
    "/api/documents/changes?limit=1", signal, "Could not read the document scan report.");
  const latest = (stamps: (string | null)[]) => stamps.filter((s): s is string => !!s).sort().pop() ?? null;
  return { current: latest(report.roots.map(r => r.current)), previous: latest(report.roots.map(r => r.previous)), total: report.total };
}

function age(stamp: string): string {
  const days = daysSince(stamp);
  return days <= 0 ? "today" : days === 1 ? "yesterday" : `${days} days ago`;
}

function plural(n: number, word: string): string {
  return `${n.toLocaleString()} ${word}${n === 1 ? "" : "s"}`;
}

const RELATION: Record<PairRow["detected"], string> = {
  copied: "one started as a copy of the other",
  same_project: "copies of one project",
  separate: "no shared history",
};

export default function Home() {
  const pairs = useLoad(loadPairs);
  const copies = useLoad(() => loadCopies());
  const waste = useLoad(signal => loadWaste(false, signal));
  const scan = useLoad(loadScan);
  const progress = useLoad(signal => loadProgress(false, signal));
  const [text, setText] = useState("");

  function search(event: FormEvent) {
    event.preventDefault();
    const query = text.trim();
    if (query) window.location.hash = "search/" + encodeURIComponent(query);
  }

  return <main className="gf-page home-page">
    <section className="home-intro" aria-labelledby="home-title">
      <h1 id="home-title">My workspace</h1>
      <p>Graphify reads your projects and documents and shows where they overlap, what only one of them has,
        which copies have gone stale and what nothing uses, so you can decide what to keep. It reports only: moving, merging and
        deleting stay with you. Your agents use the same index for quick lookups.</p>
      <form className="home-search" role="search" onSubmit={search}>
        <label className="gf-label" htmlFor="home-search">Search projects and documents</label>
        <div className="home-search-row">
          <input id="home-search" className="gf-input" type="search" value={text} maxLength={500}
            onChange={e => setText(e.target.value)} placeholder="A file, function, heading or document name" />
          <button className="gf-btn gf-btn-primary" type="submit" disabled={!text.trim()}>Search</button>
        </div>
      </form>
    </section>

    <div className="home-jobs">
      <JobCard title="Overlaps and gaps" href="#overlaps" action="Open overlaps and gaps" state={pairs}
        loading="Comparing projects. This takes a few seconds."
        render={rows => {
          const undecided = rows.filter(p => !p.decided).length;
          return <>
            <p className="home-count"><strong>{rows.length.toLocaleString()}</strong> project pair{rows.length === 1 ? "" : "s"} share files</p>
            <p className="home-detail">{rows.length ? `${undecided.toLocaleString()} with nothing decided yet. Most shared first:` :
              "No projects share history or files in the last scan."}</p>
            {rows.length > 0 && <ol className="home-pairs">{rows.slice(0, 3).map(p =>
              <li key={p.a + "|" + p.b}>
                <a href={`#overlaps/${encodeURIComponent(p.a)}/${encodeURIComponent(p.b)}`}>{p.a} · {p.b}</a>
                <span>{plural(p.overlaps, "overlap")}; {RELATION[p.detected]}</span>
              </li>)}</ol>}
          </>;
        }} />

      <JobCard title="Clean-up" href="#waste" action="Open the clean-up list" state={waste}
        loading="Checking the chosen folders for waste…"
        render={w => <>
          <p className="home-count"><strong>{w.total.toLocaleString()}</strong> item{w.total === 1 ? "" : "s"} that may be waste in your chosen folders</p>
          <p className="home-detail">{wasteKinds(w)}</p>
          <StaleCopies state={copies} />
        </>} />

      <JobCard title="What changed" href="#changes" action="See what changed" state={scan}
        loading="Reading the last document scans…"
        render={s => s.current ? <>
          <p className="home-count"><strong>{s.total.toLocaleString()}</strong> document change{s.total === 1 ? "" : "s"} between the last two scans</p>
          <ScanAge stamp={s.current} what="Last document scan" />
        </> : <p className="home-detail">No document scan saved yet. <a href="#first-project">Set up a document folder →</a></p>} />

      <JobCard title="Progress" href="#progress" action="See progress" state={progress}
        loading="Comparing with your last check…"
        render={p => p.first
          ? <p className="home-detail">No check kept yet. Mark one on Progress, and next time this shows what is new and what
            was cleaned up since.</p>
          : <>
            <p className="home-count"><strong>{p.totals.new.toLocaleString()}</strong> new and {p.totals.gone.toLocaleString()} gone since your last check</p>
            <p className="home-detail">{progressDetail(p)}</p>
            <p className="home-detail"><span className="gf-chip" data-tone="muted">Last check {age(p.since!)}</span></p>
          </>} />
    </div>

    <nav className="home-more" aria-label="Set up and other views">
      <a href="#scope">Choose code folders →</a>
      <a href="#first-project">Set up a document folder →</a>
      <a href="#evidence">Evidence maps →</a>
    </nav>
  </main>;
}

function progressDetail(p: Progress): string {
  const decided = (p.decided_since.clean_up ?? 0) + (p.decided_since.overlaps ?? 0) + (p.decided_since.copies ?? 0);
  const moved = p.lists.filter(l => l.new_count || l.gone_count).map(l =>
    `${l.title.replace(/ \(.*\)$/, "")}: ${[l.new_count ? `${l.new_count} new` : "", l.gone_count ? `${l.gone_count} gone` : ""].filter(Boolean).join(", ")}`);
  return [moved.length ? moved.join(". ") + "." : "No item came or went.",
    `${plural(decided, "choice")} recorded since.`].join(" ");
}

function wasteKinds(list: WasteList): string {
  const found = list.kinds.filter(k => k.count);
  return found.length ? found.map(k => `${k.count.toLocaleString()} ${k.title.toLowerCase()}`).join("; ") + "."
    : "Nothing found in the chosen folders.";
}

// Copy groups from the last copy scan, across every scanned folder, not only the chosen ones.
function StaleCopies({ state }: { state: Loaded<CopySummary> }) {
  if (!state || "error" in state) return null;
  const c = state.data;
  if (!c.scanned) return <p className="home-detail">No copy scan yet. Run <code>python -m backend.lookup copies scan</code> from the Graphify folder.</p>;
  return <>
    <p className="home-detail">Across every scanned folder, <a href="#findings">{c.attention.toLocaleString()} group{c.attention === 1 ? "" : "s"} of copies</a> need
      a look{c.attention ? ` (${c.diverged} diverged)` : ""}.</p>
    {c.scannedAt && <ScanAge stamp={c.scannedAt} what="Copies scanned" />}
  </>;
}

function ScanAge({ stamp, what }: { stamp: string; what: string }) {
  const old = isStaleScan(stamp);
  return <p className="home-detail">
    <span className="gf-chip" data-tone={old ? "warn" : "good"}>{what} {age(stamp)}</span>
    {old && ` Older than ${STALE_SCAN_DAYS} days: run a new scan before relying on it.`}
  </p>;
}

function JobCard<T>({ title, href, action, state, loading, render }: {
  title: string; href: string; action: string; state: Loaded<T>; loading: string; render: (data: T) => ReactNode;
}) {
  return <section className="gf-panel home-job" aria-label={title}>
    <div className="gf-panel-head"><h2 className="gf-panel-title">{title}</h2></div>
    <div className="gf-panel-body">
      {!state ? <p className="home-detail" role="status">{loading}</p>
        : "error" in state ? <p className="gf-message" data-tone="danger">{state.error}</p>
        : render(state.data)}
      <a className="home-action" href={href}>{action} →</a>
    </div>
  </section>;
}

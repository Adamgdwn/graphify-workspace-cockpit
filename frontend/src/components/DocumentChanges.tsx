import { lazy, Suspense, useEffect, useState } from "react";
import { apiErrorMessage, apiFetch } from "../api/client";
import { personalWorkspace } from "../config";
import { isStaleScan, STALE_SCAN_DAYS } from "../domain/scanAge";
import "./documentChanges.css";

const DocumentEvidence = lazy(() => import("./DocumentEvidence"));
const pageSize = 40;
const labels = { recorded: "Documented", overlap: "Overlap", proposed: "Proposed", older: "Older copy" };
const changeLabels = { added: "Newly listed", modified: "Metadata changed", availability: "Availability changed", missing: "No longer listed" };
type Connection = { status: keyof typeof labels; label: string; target: string; evidence: string };
type Item = { root: string; path: string; kind: "folder" | "document"; change: keyof typeof changeLabels; connections: Connection[] };
type Report = {
  roots: { label: string; current: string; previous: string | null; legacy: boolean }[];
  counts: Record<string, number>; total: number; items: Item[]; catalog_available: boolean; example_available: boolean;
  can_scan: boolean;
};

function review(item: Item, available: boolean) {
  if (item.change === "missing") return "Check whether this moved or was renamed.";
  if (item.kind === "folder") return "Included under the existing scan folder.";
  if (!available) return "Evidence unavailable. Check the local catalog.";
  if (item.change === "availability") return "The local or cloud-only status changed.";
  if (!item.connections.length) return "No recorded connection. Check for a handover or release reference if you expected one.";
  if (item.connections.some(e => e.status === "older")) return "Compare the cited versions before choosing which copy to keep.";
  if (item.connections.some(e => e.status === "proposed" || e.status === "overlap")) return "Review the evidence before treating this as delivered work.";
  return "Follow the documented connection to its supporting evidence.";
}

function time(stamp: string) { return new Date(stamp).toLocaleString(); }

export default function DocumentChanges({ example }: { example: boolean }) {
  const [input, setInput] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [reload, setReload] = useState(0);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState("");
  const [scanning, setScanning] = useState(false);
  const [scanMessage, setScanMessage] = useState("");
  const [scanError, setScanError] = useState("");
  const [maps, setMaps] = useState<string[]>([]);
  const selected = maps[maps.length - 1];
  useEffect(() => {
    const ctrl = new AbortController();
    setReport(null);
    setError("");
    async function read() {
      const params = new URLSearchParams({ q: query, offset: String(offset), limit: String(pageSize), example: String(example) });
      const response = await apiFetch("/api/documents/changes?" + params, { signal: ctrl.signal });
      if (!response.ok) throw new Error(await apiErrorMessage(response, "Could not read the change report."));
      const data: Report = await response.json();
      if (!ctrl.signal.aborted) {
        if (offset && offset >= data.total) setOffset(0);
        else setReport(data);
      }
    }
    read().catch(e => { if (!ctrl.signal.aborted) setError(e.message || "Could not read the change report."); });
    return () => ctrl.abort();
  }, [query, offset, reload, example]);

  async function scanForChanges() {
    if (scanning || example || !report?.can_scan) return;
    setScanning(true);
    setScanMessage("");
    setScanError("");
    try {
      const response = await apiFetch("/api/documents/scan", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
      });
      if (response.status === 403) throw new Error("Open the live report on the computer running Graphify to scan its folders.");
      if (!response.ok) throw new Error(await apiErrorMessage(response, "Could not complete the scan."));
      const result: { documents: number; text_read?: number; text_error?: string } = await response.json();
      const text = result.text_error ? ` ${result.text_error}`
        : result.text_read !== undefined ? ` Text read from ${result.text_read.toLocaleString()} new or changed documents.` : "";
      setScanMessage(`Scan verified. ${result.documents.toLocaleString()} documents listed.${text}`);
      setOffset(0);
      setReload(n => n + 1);
    } catch (e) {
      setScanError(e instanceof Error ? e.message : "Could not complete the scan.");
    } finally {
      setScanning(false);
    }
  }

  if (selected) return <Suspense fallback={<p role="status">Opening evidence map…</p>}>
    <DocumentEvidence key={selected} handle={selected} onBack={() => setMaps([])} backLabel="Scan changes" example={example}
      onRelated={handle => setMaps(path => [...path, handle])}
      onPrevious={maps.length > 1 ? () => setMaps(path => path.slice(0, -1)) : undefined}/>
  </Suspense>;
  const counts = report?.counts ?? {};
  const compared = report?.roots.some(root => root.previous);
  return <section className="scan-report" aria-labelledby="scan-report-title">
    <a className="example-map-link" href={example ? "#changes" : "#documents"}>{example ? "← My scan report" : "← Document search"}</a>
    <h2 id="scan-report-title">What changed since the last scan?</h2>
    <p>{example ? "Example report from two scans of a separate sample folder." : "Compare the last two saved document listings on this computer."} Connections show the evidence available today.</p>
    {!example && report?.can_scan && <button className="scan-action" type="button" disabled={scanning} onClick={scanForChanges}>
      {scanning ? "Scanning…" : "Scan for changes"}
    </button>}
    {(scanning || scanMessage) && <p role="status">{scanning ? "Checking configured folders and verifying the listing…" : scanMessage}</p>}
    {scanError && <p role="alert">{scanError}</p>}
    {!personalWorkspace && !example && report?.example_available && <p><a className="example-map-link" href="#scan-example">Explore the scan example →</a></p>}
    <div className="scan-tools"><form onSubmit={e => { e.preventDefault(); setOffset(0); setQuery(input.trim()); }}>
      <label>Filter by folder or filename<input type="search" value={input} maxLength={500}
        onChange={e => setInput(e.target.value)} placeholder="All included folders" /></label>
      <button type="submit">Filter</button>
    </form><button type="button" disabled={scanning} onClick={() => setReload(n => n + 1)}>Reload report</button></div>
    {error && <p role="alert">{error}</p>}
    {!report && !error && <p role="status">Reading the saved comparison…</p>}
    {report && <>
      <ul className="scan-periods" aria-label="Scans compared">{report.roots.map(root =>
        <li key={root.label}><strong>{root.label}</strong><span>{root.previous ? time(root.previous) + " → " + time(root.current)
          : root.legacy ? "Earlier listing available. Run a scan to establish folder history."
          : "Baseline saved " + time(root.current) + ". The next scan will show changes."}</span></li>)}</ul>
      {!report.roots.length && <p>No document scan has been saved on this computer.</p>}
      {!example && report.roots.some(root => isStaleScan(root.current)) && <p role="status" className="gf-message" data-tone="warn">
        The last scan is more than {STALE_SCAN_DAYS} days old, so changes since then are not shown. Choose <strong>Scan for changes</strong> to update it.</p>}
      {compared && <div className="scan-totals" aria-label="Change totals">
        {[["New folders", counts.folder_added], ["New documents", counts.document_added], ["Metadata changed", counts.document_modified],
          ["Availability changed", counts.document_availability], ["No longer listed", (counts.document_missing ?? 0) + (counts.folder_missing ?? 0)]
        ].map(([label, count]) => <div key={label}><strong>{count ?? 0}</strong><span>{label}</span></div>)}
      </div>}
      {!report.catalog_available && <p role="alert">Document changes are available. The local evidence catalog could not be read.</p>}
      {compared && !report.total && <p role="status">{query ? "No changes match this filter." : "No folder or document metadata changes between these scans."}</p>}
      {report.total > 0 && <>
        <h3>Changes to review</h3>
        <p role="status">Showing {offset + 1}–{offset + report.items.length} of {report.total}{query ? " matching “" + query + "”" : ""}.</p>
        <ul className="scan-rows">{report.items.map(item =>
          <li key={JSON.stringify([item.root, item.path, item.kind])}>
            <div><span className={"scan-tag scan-" + item.change}>{changeLabels[item.change]}</span> <small>{item.kind}</small></div>
            <h4>{item.path.split("/").pop()}</h4><code>{item.root} / {item.path}</code>
            <p>{review(item, report.catalog_available)}</p>
            {item.connections.map((e, i) => <details key={i}><summary>{labels[e.status]} · {e.target}</summary>
              <strong>{e.label}</strong><p>{e.evidence}</p></details>)}
            {item.kind === "document" && item.change !== "missing" && report.catalog_available &&
              <button type="button" onClick={() => setMaps([item.root + ":" + item.path])}>View in 3D map</button>}
          </li>)}</ul>
        {report.total > pageSize && <nav aria-label="Change pages">
          <button disabled={!offset} onClick={() => setOffset(offset - pageSize)}>Previous</button>
          <button disabled={offset + pageSize >= report.total} onClick={() => setOffset(offset + pageSize)}>Next</button>
        </nav>}
      </>}
    </>}
    {!example && <details className="scan-help"><summary>How to update this report</summary>
      <p>Choose <strong>Scan for changes</strong> on the computer running Graphify. It checks every configured document folder, includes new subfolders and refreshes the report. To run the same scan in a terminal, use the command below from the Graphify installation folder.</p>
      <p>Windows PowerShell<br/><code>.\backend\.venv\Scripts\python.exe -m backend.lookup documents scan --verify</code></p>
      <p>macOS or Linux<br/><code>backend/.venv/bin/python -m backend.lookup documents scan --verify</code></p>
      <p>A changed size or modification time flags a document for review. A move can appear as a missing path and a new path. The scan only reads directory metadata.</p>
    </details>}
  </section>;
}

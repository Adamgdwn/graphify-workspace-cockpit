import { useEffect, useState } from "react";
import { REVIEW_STATUS_LABELS } from "../domain/findings";
import {
  ROLE_LABELS,
  SOURCE_PATH_LABELS,
  VERDICT_LABELS,
  createCopyTask,
  loadWorkingCopies,
  saveCopyReview,
  type CopyGroup,
  type CopyReviewPatch,
  type OlderSide,
  type WorkingCopiesReport,
  type WorkingCopy,
} from "../domain/workingCopies";
import { WorkingStatus } from "./WorkingStatus";

// The Working copies section of the Findings tab (lookup engine Chunk 11, slice 11d).

function when(iso: string | null): string {
  return iso ? iso.slice(0, 16).replace("T", " ") : "unknown";
}

/** The folder's own name from a handle such as "profile:Code/app"; the root label for a root itself. */
function folderName(handle: string): string {
  const colon = handle.indexOf(":");
  const rel = colon >= 0 ? handle.slice(colon + 1) : "";
  return rel.split("/").filter(Boolean).pop() ?? handle.slice(0, Math.max(colon, 0));
}

export function WorkingCopiesSection() {
  const [report, setReport] = useState<WorkingCopiesReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [showDismissed, setShowDismissed] = useState(false);

  async function load() {
    setLoading(true);
    try {
      setReport(await loadWorkingCopies());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  const groups = report?.groups ?? [];
  const dismissed = groups.filter((g) => g.review_status === "dismissed").length;
  const visible = groups.filter((g) => showDismissed || g.review_status !== "dismissed");

  return (
    <section className="fnd-section" aria-labelledby="wc-heading">
      <h3 id="wc-heading" className="fnd-section-title">
        Working copies
        <span className="fnd-count">
          {report?.status === "ok" ? `${report.attention ?? 0} need attention of ${groups.length}` : "not scanned"}
        </span>
        {report?.scanned_at && <span className="fnd-meta">copy scan {when(report.scanned_at)} UTC</span>}
      </h3>
      {loading && !report && <WorkingStatus label="Loading working copies" />}
      {error && <div className="fnd-error" role="alert">{error}</div>}
      {report?.status === "not_scanned" && (
        <div className="fnd-empty">
          <p>No copy groups to show: {report.reason}.</p>
          <p>List the folders to scan in <code>working-copy-roots.json</code> beside the lookup index, then run:</p>
          <pre className="fnd-code">python -m backend.lookup copies scan --verify</pre>
        </div>
      )}
      {report?.status === "ok" && (
        <>
          <p className="fnd-meta">
            Copies of one project across your folders. The cockpit only reports: moving, merging and deleting
            copies stay with you.
          </p>
          <div className="fnd-filters">
            <label>
              <input type="checkbox" checked={showDismissed} onChange={(e) => setShowDismissed(e.target.checked)} />
              {" "}Show dismissed ({dismissed})
            </label>
          </div>
          {visible.length === 0 ? (
            <div className="fnd-empty">No copy groups to review.</div>
          ) : (
            <ol className="fnd-list">
              {visible.map((group) => <CopyGroupCard key={group.fingerprint} group={group} onChanged={load} />)}
            </ol>
          )}
        </>
      )}
    </section>
  );
}

function CopyGroupCard({ group, onChanged }: { group: CopyGroup; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function act(work: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await work();
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const review = (patch: CopyReviewPatch) => act(() => saveCopyReview(group.fingerprint, patch));
  const toggleDismissed = (handle: string) =>
    review({
      dismissed_copies: group.dismissed_copies.includes(handle)
        ? group.dismissed_copies.filter((h) => h !== handle)
        : [...group.dismissed_copies, handle],
    });
  const createTask = () =>
    act(async () => {
      const rec = await createCopyTask(group.fingerprint);
      await saveCopyReview(group.fingerprint, { status: "task-created", ...(rec.id ? { recommendation_id: rec.id } : {}) });
    });
  const groupDismissed = group.review_status === "dismissed";

  return (
    <li className={`fnd-card wc-card wc-verdict-${group.status.replace(" ", "-")}${groupDismissed ? " fnd-dismissed" : ""}`}>
      <div className="fnd-card-head">
        <span className="wc-verdict">{VERDICT_LABELS[group.status]}</span>
        <span className={`fnd-tag fnd-status-${group.review_status}`}>{REVIEW_STATUS_LABELS[group.review_status]}</span>
        <span className="fnd-detail">{group.summary}</span>
      </div>
      <table className="wc-copies">
        <thead>
          <tr>
            <th scope="col">Copy</th>
            <th scope="col">Role</th>
            <th scope="col">State</th>
            <th scope="col">Compared with the kept copy</th>
            <th scope="col">Who</th>
            <th scope="col"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {group.copies.map((copy) => (
            <CopyRow
              key={copy.handle}
              copy={copy}
              busy={busy}
              ownerCurrent={group.owner_current === copy.handle}
              onMarkCurrent={() => review({ current_copy: copy.handle })}
              onClearCurrent={() => review({ current_copy: null })}
              onToggleDismissed={() => toggleDismissed(copy.handle)}
            />
          ))}
        </tbody>
      </table>
      {group.next_steps.length > 0 && (
        <div className="wc-steps">
          <div className="wc-steps-title">Next steps</div>
          <ol>{group.next_steps.map((step) => <li key={step}>{step}</li>)}</ol>
        </div>
      )}
      {error && <div className="fnd-error" role="alert">{error}</div>}
      <div className="fnd-card-foot">
        <code className="fnd-fingerprint" title="Stable ID for this copy group">{group.fingerprint}</code>
        <button type="button" className="fnd-btn" disabled={busy || group.review_status === "task-created"} onClick={createTask}>
          {group.review_status === "task-created" ? "Task created" : "Create task"}
        </button>
        <button type="button" className="fnd-btn" disabled={busy}
          onClick={() => review({ status: groupDismissed ? "untriaged" : "dismissed" })}>
          {groupDismissed ? "Restore group" : "Dismiss group"}
        </button>
      </div>
    </li>
  );
}

function StaleFlags({ side, location }: { side: OlderSide; location: string }) {
  const [open, setOpen] = useState(false);
  if (!side.files.length) return null;
  return (
    <details className="wc-stale" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary><strong>Possibly stale {location}</strong> · {side.files.length} older {side.files.length === 1 ? "file" : "files"}
        {side.folders.length > 0 && ` · ${side.folders.length} candidate ${side.folders.length === 1 ? "folder" : "folders"}`}
      </summary>
      {open && (
        <>
          <p>These shared files differed in size or hash and had an earlier modification time at the scan.</p>
          {side.folders.length > 0 && <>
            <strong>Candidate folders</strong>
            <ul>{side.folders.map(({ path, older_files }) => <li key={path}>
              {path === "." ? "Whole copy" : <code>{path}/</code>} · {older_files} older files
            </li>)}</ul>
          </>}
          <strong>Older files</strong>
          <ul>{side.files.map(path => <li key={path}><code>{path}</code></li>)}</ul>
        </>
      )}
    </details>
  );
}

function CopyRow({
  copy,
  busy,
  ownerCurrent,
  onMarkCurrent,
  onClearCurrent,
  onToggleDismissed,
}: {
  copy: WorkingCopy;
  busy: boolean;
  ownerCurrent: boolean;
  onMarkCurrent: () => void;
  onClearCurrent: () => void;
  onToggleDismissed: () => void;
}) {
  const state = [
    copy.kind === "git" ? `git ${copy.branch ?? "(branch not read)"}`
      : copy.release_package ? "Likely unpacked Python release" : "plain folder",
    copy.mode === "metadata" ? "metadata only" : null,
    `changed ${when(copy.newest_change)}`,
    copy.uncommitted ? `${copy.uncommitted} uncommitted${copy.uncommitted_examples ? ` (${copy.uncommitted_examples})` : ""}` : null,
    copy.unpushed ? `${copy.unpushed} ahead of recorded upstream` : null,
    copy.kind === "git" && copy.unpushed == null ? "upstream comparison unavailable" : null,
  ].filter(Boolean).join(" · ");
  const canBeCurrent = copy.in_verdict && copy.role !== "current" && copy.role !== "dismissed";

  return (
    <tr className={`wc-role-${copy.role.replace(" ", "-")}`}>
      <th scope="row" className="wc-handle" title={copy.handle}>
        <span className="wc-name">{folderName(copy.handle)}</span>
        <span className="wc-path">{copy.handle}</span>
      </th>
      <td><span className="wc-role">{ROLE_LABELS[copy.role]}{ownerCurrent ? " (yours)" : ""}</span></td>
      <td>{state}</td>
      <td>
        {copy.file_age && <>
          <StaleFlags side={copy.file_age.here} location="in this copy" />
          <StaleFlags side={copy.file_age.in_reference} location="in the kept copy" />
          {copy.file_age.same_time.length > 0 && <details>
            <summary>{copy.file_age.same_time.length} differing files with the same modification time</summary>
            <ul>{copy.file_age.same_time.map(path => <li key={path}><code>{path}</code></li>)}</ul>
          </details>}
        </>}
        {copy.has && <p><strong>This copy</strong> {copy.has}</p>}
        {copy.lacks && <p><strong>Kept copy</strong> {copy.lacks}</p>}
        {copy.unconfirmed > 0 && <p>{copy.unconfirmed} same-size files with unverified contents</p>}
        {copy.source_paths && Object.entries(copy.source_paths).filter(([key]) =>
          !copy.file_age || !key.startsWith("newer_")).map(([key, paths]) => (
          <details key={key}>
            <summary>{SOURCE_PATH_LABELS[key as keyof typeof SOURCE_PATH_LABELS]} ({paths.length} paths)</summary>
            <ul>{paths.map((path) => <li key={path}><code>{path}</code></li>)}</ul>
          </details>
        ))}
        {copy.comparison_basis === "commits" && <p className="fnd-meta">Git history compared. File ages unavailable.</p>}
        {copy.file_age && !copy.has && !copy.lacks && !copy.unconfirmed && !copy.file_age.same_time.length &&
          <span className="fnd-meta">No recorded file differences.</span>}
        {!copy.comparison_basis && !copy.has && !copy.lacks && !copy.unconfirmed && "—"}
      </td>
      <td>{copy.who || "—"}</td>
      <td className="wc-actions">
        {canBeCurrent && (
          <button type="button" className="fnd-link" disabled={busy} onClick={onMarkCurrent}>Mark current</button>
        )}
        {ownerCurrent && (
          <button type="button" className="fnd-link" disabled={busy} onClick={onClearCurrent}>Clear my choice</button>
        )}
        {copy.in_verdict && copy.role !== "current" && copy.role !== "suggested" && (
          <button type="button" className="fnd-link" disabled={busy} onClick={onToggleDismissed}>
            {copy.role === "dismissed" ? "Restore" : "Keep on purpose"}
          </button>
        )}
      </td>
    </tr>
  );
}

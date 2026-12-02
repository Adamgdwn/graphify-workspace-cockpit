import { useState } from "react";
import {
  REVIEW_STATUS_LABELS,
  createFindingTask,
  methodLabel,
  repoCount,
  saveReview,
  triageFinding,
  type Finding,
  type ReviewRecord,
  type ReviewStatus,
  type TriageResult,
} from "../domain/findings";
import { useToast } from "./Toast";

// One overlap finding with its review workflow: triage by the local model,
// a recommendation ("Create task"), and dismiss or reopen. Used by the
// Findings tab and the Map's Overlap panel, so both review the same way.

const LOCATIONS_SHOWN = 6;

const VERDICT_LABELS: Record<TriageResult["verdict"], string> = {
  duplicate: "Duplicate",
  reference: "Reference",
  related: "Related",
  unknown: "Unknown",
};

interface Props {
  finding: Finding;
  review?: ReviewRecord;
  onReviewChange: (fingerprint: string, record: ReviewRecord) => void;
  onShow?: (finding: Finding) => void;
  shown?: boolean;
}

export function OverlapFindingCard({ finding, review, onReviewChange, onShow, shown = false }: Props) {
  const [expanded, setExpanded] = useState(false);
  const [busy, setBusy] = useState<"triage" | "task" | "status" | null>(null);
  const { addToast } = useToast();
  const status: ReviewStatus = review?.status ?? "untriaged";
  const triage = review?.triage_result;
  const locations = expanded ? finding.locations : finding.locations.slice(0, LOCATIONS_SHOWN);
  const repos = repoCount(finding);

  async function run(kind: "triage" | "task" | "status", work: () => Promise<ReviewRecord>) {
    setBusy(kind);
    try {
      onReviewChange(finding.fingerprint, await work());
    } catch (e) {
      addToast(e instanceof Error ? e.message : String(e), "error");
    } finally {
      setBusy(null);
    }
  }

  const triageNow = () => run("triage", async () => {
    const result = await triageFinding(finding.fingerprint);
    const next = status === "task-created" || status === "dismissed" ? status : "triaged";
    return saveReview(finding.fingerprint, next, { triage_result: result });
  });
  const createTask = () => run("task", async () => {
    const rec = await createFindingTask(finding.fingerprint, triage);
    addToast("Recommendation created", "success");
    return saveReview(finding.fingerprint, "task-created", rec.id ? { recommendation_id: rec.id } : {});
  });
  const toggleDismissed = () => run("status", () =>
    saveReview(finding.fingerprint, status === "dismissed" ? (triage ? "triaged" : "untriaged") : "dismissed"));

  return (
    <li className={`fnd-card${status === "dismissed" ? " fnd-dismissed" : ""}${shown ? " fnd-card-shown" : ""}`}>
      <div className="fnd-card-head">
        <span className="fnd-method">{methodLabel(finding.method)}</span>
        <span className="fnd-score">{Math.round(finding.score * 100)}%</span>
        <span className="fnd-repos">{repos} {repos === 1 ? "repository" : "repositories"}</span>
        {finding.known && <span className="fnd-tag">known</span>}
        <span className={`fnd-tag fnd-status-${status}`}>{REVIEW_STATUS_LABELS[status]}</span>
        <span className="fnd-detail">{finding.detail}</span>
      </div>
      <ul className="fnd-locations">
        {locations.map((l) => <li key={l.handle}><code>{l.handle}</code></li>)}
      </ul>
      {finding.locations.length > LOCATIONS_SHOWN && (
        <button type="button" className="fnd-link" onClick={() => setExpanded((v) => !v)}>
          {expanded ? "Show fewer" : `Show all ${finding.locations.length} locations`}
        </button>
      )}
      <div className="fnd-action">{finding.action}</div>
      {triage && <TriageSummary triage={triage} />}
      <div className="fnd-card-foot">
        <code className="fnd-fingerprint" title="Stable ID for this finding">{finding.fingerprint}</code>
        {onShow && (
          <button type="button" className="fnd-btn" onClick={() => onShow(finding)}>
            {shown ? "Shown on map" : "Show on map"}
          </button>
        )}
        <button type="button" className="fnd-btn" disabled={busy !== null} onClick={triageNow}
                title="Ask the local model to classify this overlap">
          {busy === "triage" ? "Triaging…" : triage ? "Triage again" : "Triage"}
        </button>
        <button type="button" className="fnd-btn" disabled={busy !== null || status === "task-created"} onClick={createTask}>
          {busy === "task" ? "Creating…" : status === "task-created" ? "Task created" : "Create task"}
        </button>
        <button type="button" className="fnd-btn" disabled={busy !== null} onClick={toggleDismissed}>
          {busy === "status" ? "Saving…" : status === "dismissed" ? "Reopen" : "Dismiss as intended"}
        </button>
      </div>
    </li>
  );
}

function TriageSummary({ triage }: { triage: TriageResult }) {
  const lists: Array<[string, string[] | undefined]> = [
    ["Similar", triage.similarities],
    ["Different", triage.differences],
    ["Canonical source", triage.canonicality_signals],
    ["Open questions", triage.open_questions],
  ];
  return (
    <div className="fnd-triage">
      <div className="fnd-triage-head">
        <strong>{VERDICT_LABELS[triage.verdict] ?? triage.verdict}</strong>
        <span>{Math.round(triage.confidence * 100)}% confidence</span>
        {triage.model && <span className="fnd-meta">{triage.model}</span>}
      </div>
      {triage.reason && <p>{triage.reason}</p>}
      {triage.action && <p><strong>Next step:</strong> {triage.action}</p>}
      {triage.decision_impact && <p>{triage.decision_impact}</p>}
      {lists.filter(([, items]) => items?.length).map(([title, items]) => (
        <details key={title}>
          <summary>{title}</summary>
          <ul>{items!.slice(0, 5).map((item, i) => <li key={i}>{item}</li>)}</ul>
        </details>
      ))}
    </div>
  );
}

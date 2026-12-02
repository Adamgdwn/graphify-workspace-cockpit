import { useEffect, useMemo, useState } from "react";
import {
  REVIEW_STATUS_LABELS,
  loadFindings,
  loadReviews,
  methodLabel,
  reviewStatus,
  type Finding,
  type FindingsReport,
  type ReviewRecord,
  type ReviewStatus,
} from "../domain/findings";
import { FindingsUnavailable } from "../tabs/Findings";
import { OverlapFindingCard } from "./OverlapFindingCard";
import { WorkingStatus } from "./WorkingStatus";

// The Map's Overlap mode: the same overlap findings and review workflow as the
// Findings tab, with "Show on map" to highlight a finding's files or groups.

type StatusFilter = "active" | ReviewStatus;
const PAGE = 25;

interface Props {
  // Only the findings behind one line of the Overview overlap layer, when one was tapped.
  only?: { label: string; fingerprints: string[] } | null;
  onClearOnly?: () => void;
  focusFingerprint: string | null;
  shownFingerprint: string | null;
  onShow: (finding: Finding) => void;
  onClose: () => void;
}

export function MapOverlapPanel({ only, onClearOnly, focusFingerprint, shownFingerprint, onShow, onClose }: Props) {
  const [report, setReport] = useState<FindingsReport | null>(null);
  const [reviews, setReviews] = useState<Record<string, ReviewRecord>>({});
  const [error, setError] = useState<string | null>(null);
  const [method, setMethod] = useState("all");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("active");
  const [shown, setShown] = useState(PAGE);

  useEffect(() => {
    let cancelled = false;
    Promise.all([loadFindings(), loadReviews().catch(() => ({}))])
      .then(([found, saved]) => {
        if (cancelled) return;
        setReport(found);
        setReviews(saved);
      })
      .catch((e) => !cancelled && setError(e instanceof Error ? e.message : String(e)));
    return () => { cancelled = true; };
  }, []);

  // A hand-off from the Command Center names one finding: show it, whatever its status.
  const focused = report?.overlaps?.find((f) => f.fingerprint === focusFingerprint) ?? null;
  useEffect(() => {
    if (focused && focused.fingerprint !== shownFingerprint) onShow(focused);
  }, [focused]); // eslint-disable-line react-hooks/exhaustive-deps

  const overlaps = useMemo(() => (report?.overlaps ?? []).filter((f) => !f.known), [report]);
  const counts = useMemo(() => {
    const tally: Record<StatusFilter, number> = { active: 0, untriaged: 0, triaged: 0, "task-created": 0, dismissed: 0 };
    for (const f of overlaps) {
      const status = reviewStatus(reviews, f.fingerprint);
      tally[status] += 1;
      if (status !== "dismissed") tally.active += 1;
    }
    return tally;
  }, [overlaps, reviews]);
  const methods = useMemo(() => [...new Set(overlaps.map((f) => f.method))], [overlaps]);
  const onlySet = useMemo(() => (only ? new Set(only.fingerprints) : null), [only]);
  const visible = useMemo(() => {
    const matching = overlaps.filter((f) => {
      if (onlySet && !onlySet.has(f.fingerprint)) return false;
      if (method !== "all" && f.method !== method) return false;
      const status = reviewStatus(reviews, f.fingerprint);
      return statusFilter === "active" ? status !== "dismissed" : status === statusFilter;
    });
    return focused && !matching.includes(focused) ? [focused, ...matching] : matching;
  }, [overlaps, onlySet, reviews, method, statusFilter, focused]);

  return (
    <aside className="map-panel map-overlap-panel" aria-label="Overlap findings">
      <div className="map-panel-head">
        <span className="map-panel-name">Overlap findings</span>
        <button className="map-panel-close" onClick={onClose} aria-label="Close">✕</button>
      </div>
      <div className="map-overlap-body">
        {error ? (
          <div className="fnd-error" role="alert">{error}</div>
        ) : !report ? (
          <WorkingStatus label="Loading findings" />
        ) : report.status !== "ok" ? (
          <FindingsUnavailable reason={report.reason} />
        ) : (
          <>
            <div className="fnd-filters">
              <select value={method} onChange={(e) => { setMethod(e.target.value); setShown(PAGE); }} aria-label="Method">
                <option value="all">All methods</option>
                {methods.map((name) => <option key={name} value={name}>{methodLabel(name)}</option>)}
              </select>
              <select
                value={statusFilter}
                onChange={(e) => { setStatusFilter(e.target.value as StatusFilter); setShown(PAGE); }}
                aria-label="Review status"
              >
                <option value="active">Active ({counts.active})</option>
                {(Object.keys(REVIEW_STATUS_LABELS) as ReviewStatus[]).map((status) => (
                  <option key={status} value={status}>{REVIEW_STATUS_LABELS[status]} ({counts[status]})</option>
                ))}
              </select>
            </div>
            {only ? (
              <p className="fnd-meta">
                {only.label}.{" "}
                <button type="button" className="fnd-link-btn" onClick={() => { setShown(PAGE); onClearOnly?.(); }}>
                  Show all findings
                </button>
              </p>
            ) : (
              <p className="fnd-meta">
                Known (baseline) findings are left out here; the Findings tab shows them. In Overview, line
                thickness shows how much two groups share; tap a line to list its findings.
              </p>
            )}
            {visible.length === 0 ? (
              <div className="fnd-empty">No overlap findings match.</div>
            ) : (
              <ol className="fnd-list">
                {visible.slice(0, shown).map((f) => (
                  <OverlapFindingCard
                    key={f.fingerprint}
                    finding={f}
                    review={reviews[f.fingerprint]}
                    onReviewChange={(fingerprint, record) => setReviews((current) => ({ ...current, [fingerprint]: record }))}
                    onShow={onShow}
                    shown={f.fingerprint === shownFingerprint}
                  />
                ))}
              </ol>
            )}
            {visible.length > shown && (
              <button type="button" className="fnd-btn" onClick={() => setShown((n) => n + PAGE)}>
                Show {Math.min(PAGE, visible.length - shown)} more
              </button>
            )}
          </>
        )}
      </div>
    </aside>
  );
}

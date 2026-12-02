import { useEffect, useMemo, useState } from "react";
import { apiErrorMessage, apiFetch } from "../api/client";
import { useToast } from "../components/Toast";
import { WorkingStatus } from "../components/WorkingStatus";

// Overlaps and gaps from the lookup index's findings scan (GET /api/findings).
// The rules live server-side (backend/services/findings.py); this page only
// filters and records review status, keyed by each finding's fingerprint.

interface FindingLocation {
  repo: string;
  path: string;
  start_line: number | null;
  end_line: number | null;
  handle: string;
}

interface Finding {
  fingerprint: string;
  method: string;
  score: number;
  action: string;
  detail: string;
  known: boolean;
  locations: FindingLocation[];
}

interface CheckInfo {
  expectation: string;
  action: string;
  default: boolean;
}

type CheckStatus = "pass" | "fail" | "skip" | "unknown";

interface FindingsReport {
  status: "ok" | "not_indexed";
  reason: string | null;
  scan?: Record<string, string>;
  baseline_recorded_at?: string | null;
  overlaps?: Finding[];
  gaps?: Finding[];
  checks?: Record<string, Record<string, CheckStatus>>;
  repo_problems?: Record<string, string[]>;
  check_info: Record<string, CheckInfo>;
}

type ReviewStatus = "untriaged" | "triaged" | "task-created" | "dismissed";

interface ReviewRecord {
  status: ReviewStatus;
  updated_at?: string;
}

const METHOD_LABELS: Record<string, string> = {
  exact_file: "Identical files",
  exact_section: "Identical sections",
  token_clone: "Copied code",
  near_duplicate: "Near-duplicate documents",
  semantic: "Similar meaning",
};

const CHECK_TEXT: Record<CheckStatus, string> = { pass: "pass", fail: "fail", skip: "skip", unknown: "?" };
const PAGE = 100;

function methodLabel(method: string): string {
  return METHOD_LABELS[method] ?? method.replace(/_/g, " ");
}

function scanLine(report: FindingsReport): string {
  const scan = report.scan ?? {};
  const when = scan.scanned_at ? `${scan.scanned_at.slice(0, 16).replace("T", " ")} UTC` : "an unknown time";
  const semantic = scan.semantic && scan.semantic !== "off" ? `; semantic tier: ${scan.semantic}` : "";
  return `Scanned ${when}: ${scan.files_read ?? "?"} files compared, ${scan.files_skipped ?? "?"} skipped${semantic}`;
}

function repoCount(finding: Finding): number {
  return new Set(finding.locations.map((l) => l.repo)).size;
}

export function Findings() {
  const [report, setReport] = useState<FindingsReport | null>(null);
  const [reviews, setReviews] = useState<Record<string, ReviewRecord>>({});
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [method, setMethod] = useState("all");
  const [repo, setRepo] = useState("all");
  const [showKnown, setShowKnown] = useState(false);
  const [showDismissed, setShowDismissed] = useState(false);
  const [shown, setShown] = useState(PAGE);
  const [saving, setSaving] = useState<string | null>(null);
  const { addToast } = useToast();

  async function load() {
    setLoading(true);
    try {
      const [findingsResponse, statusResponse] = await Promise.all([
        apiFetch(`/api/findings`),
        apiFetch(`/overlap/status`),
      ]);
      if (!findingsResponse.ok) throw new Error(await apiErrorMessage(findingsResponse));
      setReport(await findingsResponse.json());
      if (statusResponse.ok) {
        const body = (await statusResponse.json()) as { pairs?: Record<string, ReviewRecord> };
        setReviews(body.pairs ?? {});
      }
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

  async function setReview(fingerprint: string, status: ReviewStatus) {
    setSaving(fingerprint);
    try {
      const r = await apiFetch(`/overlap/status/${encodeURIComponent(fingerprint)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status }),
      });
      if (!r.ok) throw new Error(await apiErrorMessage(r));
      const record = (await r.json()) as ReviewRecord;
      setReviews((current) => ({ ...current, [fingerprint]: record }));
    } catch (e) {
      addToast(e instanceof Error ? e.message : String(e), "error");
    } finally {
      setSaving(null);
    }
  }

  const overlaps = report?.overlaps ?? [];
  const methods = useMemo(() => {
    const counts = new Map<string, number>();
    for (const f of overlaps) counts.set(f.method, (counts.get(f.method) ?? 0) + 1);
    return [...counts.entries()];
  }, [overlaps]);
  const repos = useMemo(
    () => [...new Set(overlaps.flatMap((f) => f.locations.map((l) => l.repo)))].sort(),
    [overlaps],
  );
  const visible = useMemo(
    () => overlaps.filter((f) => {
      if (method !== "all" && f.method !== method) return false;
      if (repo !== "all" && !f.locations.some((l) => l.repo === repo)) return false;
      if (f.known && !showKnown) return false;
      if (reviews[f.fingerprint]?.status === "dismissed" && !showDismissed) return false;
      return true;
    }),
    [overlaps, method, repo, showKnown, showDismissed, reviews],
  );
  const knownCount = overlaps.filter((f) => f.known).length;
  const dismissedCount = overlaps.filter((f) => reviews[f.fingerprint]?.status === "dismissed").length;

  useEffect(() => setShown(PAGE), [method, repo, showKnown, showDismissed]);

  if (loading && !report) {
    return (
      <div className="fnd-pane">
        <WorkingStatus label="Loading findings" detail="Reading the last findings scan" />
      </div>
    );
  }
  if (error) {
    return (
      <div className="fnd-pane">
        <div className="fnd-error" role="alert">{error}</div>
        <button type="button" className="fnd-btn" onClick={load}>Try again</button>
      </div>
    );
  }
  if (!report || report.status !== "ok") {
    return (
      <div className="fnd-pane">
        <h2 className="fnd-title">Findings</h2>
        <div className="fnd-empty">
          <p>No findings to show: {report?.reason ?? "the lookup index did not answer"}.</p>
          <p>Build the lookup index and scan it from this repository:</p>
          <pre className="fnd-code">python -m backend.lookup index add &lt;repository folder&gt;{"\n"}python -m backend.lookup index scan</pre>
        </div>
      </div>
    );
  }

  return (
    <div className="fnd-pane">
      <div className="fnd-header">
        <h2 className="fnd-title">Findings</h2>
        <span className="fnd-meta">
          {scanLine(report)}
          {report.baseline_recorded_at
            ? `; baseline ${report.baseline_recorded_at.slice(0, 10)} (${knownCount} known)`
            : "; no baseline recorded"}
        </span>
        <button type="button" className="fnd-btn" onClick={load} disabled={loading}>
          {loading ? "Refreshing…" : "Refresh"}
        </button>
      </div>

      <GapMatrix report={report} />

      <section className="fnd-section" aria-labelledby="fnd-overlaps-heading">
        <h3 id="fnd-overlaps-heading" className="fnd-section-title">
          Overlaps <span className="fnd-count">{visible.length} of {overlaps.length}</span>
        </h3>
        <div className="fnd-filters">
          <label>
            Method{" "}
            <select value={method} onChange={(e) => setMethod(e.target.value)}>
              <option value="all">All methods</option>
              {methods.map(([name, count]) => (
                <option key={name} value={name}>{methodLabel(name)} ({count})</option>
              ))}
            </select>
          </label>
          <label>
            Repository{" "}
            <select value={repo} onChange={(e) => setRepo(e.target.value)}>
              <option value="all">All repositories</option>
              {repos.map((name) => <option key={name} value={name}>{name}</option>)}
            </select>
          </label>
          <label>
            <input type="checkbox" checked={showKnown} onChange={(e) => setShowKnown(e.target.checked)} />
            {" "}Show known ({knownCount})
          </label>
          <label>
            <input type="checkbox" checked={showDismissed} onChange={(e) => setShowDismissed(e.target.checked)} />
            {" "}Show dismissed ({dismissedCount})
          </label>
        </div>
        {visible.length === 0 ? (
          <div className="fnd-empty">No overlaps match these filters.</div>
        ) : (
          <ol className="fnd-list">
            {visible.slice(0, shown).map((f) => (
              <OverlapCard
                key={f.fingerprint}
                finding={f}
                review={reviews[f.fingerprint]}
                saving={saving === f.fingerprint}
                onReview={(status) => setReview(f.fingerprint, status)}
              />
            ))}
          </ol>
        )}
        {visible.length > shown && (
          <button type="button" className="fnd-btn" onClick={() => setShown((n) => n + PAGE)}>
            Show {Math.min(PAGE, visible.length - shown)} more
          </button>
        )}
      </section>
    </div>
  );
}

function GapMatrix({ report }: { report: FindingsReport }) {
  const checks = report.checks ?? {};
  const repos = Object.keys(checks).sort();
  const names = Object.keys(report.check_info).filter((name) => repos.some((r) => checks[r][name]));
  const failing = names.filter((name) => repos.some((r) => checks[r][name] === "fail"));
  const problems = report.repo_problems ?? {};

  return (
    <section className="fnd-section" aria-labelledby="fnd-gaps-heading">
      <h3 id="fnd-gaps-heading" className="fnd-section-title">
        Gaps <span className="fnd-count">{report.gaps?.length ?? 0} failed checks</span>
      </h3>
      {repos.length === 0 ? (
        <div className="fnd-empty">The last scan ran no checks.</div>
      ) : (
        <div className="fnd-matrix-wrap">
          <table className="fnd-matrix">
            <thead>
              <tr>
                <th scope="col">Repository</th>
                {names.map((name) => (
                  <th key={name} scope="col" title={report.check_info[name].expectation}>{name.replace(/_/g, " ")}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {repos.map((r) => (
                <tr key={r}>
                  <th scope="row">
                    {r}
                    {problems[r]?.length ? (
                      <span className="fnd-stale" title={problems[r].join("; ")}> (not current)</span>
                    ) : null}
                  </th>
                  {names.map((name) => {
                    const status = checks[r][name] ?? "unknown";
                    return <td key={name} className={`fnd-cell fnd-${status}`}>{CHECK_TEXT[status]}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {failing.length > 0 && (
        <ul className="fnd-fixes">
          {failing.map((name) => (
            <li key={name}><strong>{name.replace(/_/g, " ")}:</strong> {report.check_info[name].action}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

const LOCATIONS_SHOWN = 6;

function OverlapCard({ finding, review, saving, onReview }: {
  finding: Finding;
  review?: ReviewRecord;
  saving: boolean;
  onReview: (status: ReviewStatus) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const dismissed = review?.status === "dismissed";
  const locations = expanded ? finding.locations : finding.locations.slice(0, LOCATIONS_SHOWN);
  const repos = repoCount(finding);

  return (
    <li className={`fnd-card${dismissed ? " fnd-dismissed" : ""}`}>
      <div className="fnd-card-head">
        <span className={`fnd-method fnd-method-${finding.method}`}>{methodLabel(finding.method)}</span>
        <span className="fnd-score">{Math.round(finding.score * 100)}%</span>
        <span className="fnd-repos">{repos} {repos === 1 ? "repository" : "repositories"}</span>
        {finding.known && <span className="fnd-tag">known</span>}
        {dismissed && <span className="fnd-tag">dismissed</span>}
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
      <div className="fnd-card-foot">
        <code className="fnd-fingerprint" title="Stable ID for this finding">{finding.fingerprint}</code>
        <button
          type="button"
          className="fnd-btn"
          disabled={saving}
          onClick={() => onReview(dismissed ? "untriaged" : "dismissed")}
        >
          {saving ? "Saving…" : dismissed ? "Reopen" : "Dismiss as intended"}
        </button>
      </div>
    </li>
  );
}

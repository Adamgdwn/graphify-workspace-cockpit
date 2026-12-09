import { useEffect, useMemo, useState } from "react";
import { OverlapFindingCard } from "../components/OverlapFindingCard";
import { WorkingCopiesSection } from "../components/WorkingCopies";
import { WorkingStatus } from "../components/WorkingStatus";
import {
  loadFindings,
  loadReviews,
  methodLabel,
  reviewStatus,
  type CheckStatus,
  type FindingsReport,
  type ReviewRecord,
} from "../domain/findings";

// Overlaps and gaps from the lookup index's findings scan (GET /api/findings).

const CHECK_TEXT: Record<CheckStatus, string> = { pass: "pass", fail: "fail", skip: "skip", unknown: "?" };
const PAGE = 100;

function scanLine(report: FindingsReport): string {
  const scan = report.scan ?? {};
  const when = scan.scanned_at ? `${scan.scanned_at.slice(0, 16).replace("T", " ")} UTC` : "an unknown time";
  const semantic = scan.semantic && scan.semantic !== "off" ? `; semantic tier: ${scan.semantic}` : "";
  return `Scanned ${when}: ${scan.files_read ?? "?"} files compared, ${scan.files_skipped ?? "?"} skipped${semantic}`;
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

  async function load() {
    setLoading(true);
    try {
      const [found, saved] = await Promise.all([loadFindings(), loadReviews().catch(() => ({}))]);
      setReport(found);
      setReviews(saved);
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
      if (reviewStatus(reviews, f.fingerprint) === "dismissed" && !showDismissed) return false;
      return true;
    }),
    [overlaps, method, repo, showKnown, showDismissed, reviews],
  );
  const knownCount = overlaps.filter((f) => f.known).length;
  const dismissedCount = overlaps.filter((f) => reviewStatus(reviews, f.fingerprint) === "dismissed").length;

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
        <h2 className="fnd-title">Stale copies</h2>
        <FindingsUnavailable reason={report?.reason} />
        <WorkingCopiesSection />
      </div>
    );
  }

  return (
    <div className="fnd-pane">
      <div className="fnd-header">
        <h2 className="fnd-title">Stale copies</h2>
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

      <WorkingCopiesSection />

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
              <OverlapFindingCard
                key={f.fingerprint}
                finding={f}
                review={reviews[f.fingerprint]}
                onReviewChange={(fingerprint, record) => setReviews((current) => ({ ...current, [fingerprint]: record }))}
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

export function FindingsUnavailable({ reason }: { reason?: string | null }) {
  return (
    <div className="fnd-empty">
      <p>No findings to show: {reason ?? "the lookup index did not answer"}.</p>
      <p>Build the lookup index and scan it from this repository:</p>
      <pre className="fnd-code">python -m backend.lookup index add &lt;repository folder&gt;{"\n"}python -m backend.lookup index scan [--semantic]</pre>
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

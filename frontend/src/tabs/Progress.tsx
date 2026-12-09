import { useCallback, useEffect, useState } from "react";
import { daysSince } from "../domain/scanAge";
import { loadProgress, markChecked, WASTE_LISTS, type Progress as ProgressAnswer, type ProgressEntry, type ProgressList } from "../domain/progress";
import "./progress.css";

// The progress check (plan slice M8): what is new and what is gone in the clean-up list, the overlapping
// project pairs and the copy groups since the owner's last check. Marking a check keeps today's lists.

const SHOWN = 10;

function plural(n: number, word: string): string {
  return `${n.toLocaleString()} ${word}${n === 1 ? "" : "s"}`;
}

function when(stamp: string): string {
  const date = new Date(stamp);
  if (Number.isNaN(date.getTime())) return stamp;
  const days = daysSince(stamp);
  const ago = days <= 0 ? "today" : days === 1 ? "yesterday" : `${days} days ago`;
  return `${date.toLocaleString([], { dateStyle: "medium", timeStyle: "short" })} (${ago})`;
}

export function Progress() {
  const [answer, setAnswer] = useState<ProgressAnswer | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"" | "checking" | "marking">("");

  const run = useCallback((work: () => Promise<ProgressAnswer>, state: "checking" | "marking") => {
    setBusy(state);
    setError(null);
    work().then(setAnswer).catch((e) => setError(e instanceof Error ? e.message : String(e))).finally(() => setBusy(""));
  }, []);

  useEffect(() => { run(() => loadProgress(false), "checking"); }, [run]);

  const changed = answer?.lists.filter((l) => l.new_count || l.gone_count || l.changed.length || l.note) ?? [];
  const same = answer?.lists.filter((l) => !changed.includes(l)) ?? [];
  const decided = answer ? (answer.decided_since.clean_up ?? 0) + (answer.decided_since.overlaps ?? 0) + (answer.decided_since.copies ?? 0) : 0;

  return (
    <div className="gf-page progress-page">
      <div className="gf-page-head">
        <div>
          <h1>Progress</h1>
          <p>What is new and what is gone in your clean-up list, the overlapping project pairs and the copy groups
            since your last check, and the choices you recorded since then. <strong>Mark as checked</strong> keeps
            today's lists as the new starting point.</p>
        </div>
      </div>
      {error && <p className="gf-message" data-tone="danger">{error}</p>}
      {!answer && !error && <p className="gf-message" role="status">Comparing today's lists with your last check…</p>}
      {answer && (
        <>
          <div className="progress-status">
            <span>{answer.first ? "No check kept yet." : <>Last check: <strong>{when(answer.since!)}</strong></>}</span>
            <button type="button" className="gf-btn gf-btn-primary" disabled={!!busy} onClick={() => run(markChecked, "marking")}>
              {busy === "marking" ? "Keeping…" : "Mark as checked"}</button>
            <button type="button" className="gf-btn" disabled={!!busy} onClick={() => run(() => loadProgress(true), "checking")}>
              {busy === "checking" ? "Checking…" : "Check clean-up again"}</button>
          </div>
          {answer.first ? (
            <p className="gf-message" data-tone="info">Mark as checked keeps today's lists. Next time, this page shows what
              is new and what was cleaned up since then.</p>
          ) : (
            <div className="gf-stats progress-stats" aria-label="Since the last check">
              <div className="gf-stat"><strong>{answer.totals.new.toLocaleString()}</strong><span>New</span></div>
              <div className="gf-stat"><strong>{answer.totals.gone.toLocaleString()}</strong><span>Gone</span></div>
              <div className="gf-stat"><strong>{answer.totals.changed.toLocaleString()}</strong><span>Pairs with more or fewer overlaps</span></div>
              <div className="gf-stat"><strong>{decided.toLocaleString()}</strong><span>Choices recorded</span></div>
            </div>
          )}
          {!answer.first && changed.map((l) => <ListPanel key={l.id} list={l} />)}
          {(answer.first || same.length > 0) && <section className="gf-panel" aria-labelledby="progress-today">
            <div className="gf-panel-head"><span className="gf-panel-title" id="progress-today">
              {answer.first ? "Today's lists" : changed.length ? "No change in these lists" : "Nothing changed since the last check"}</span></div>
            <div className="gf-panel-body">
              <ul className="progress-counts">
                {(answer.first ? answer.lists : same).map((l) => (
                  <li key={l.id}><a href={l.link ?? "#start"}>{l.title}</a><span>{l.now.toLocaleString()}</span></li>
                ))}
              </ul>
            </div>
          </section>}
          {answer.notes.map((n) => <p key={n} className="gf-help">{n}</p>)}
          {answer.waste_checked_at && <p className="gf-help">The clean-up list was checked {when(answer.waste_checked_at)}; it is kept for an hour.</p>}
          {answer.history.length > 0 && <History answer={answer} />}
        </>
      )}
    </div>
  );
}

function ListPanel({ list }: { list: ProgressList }) {
  return (
    <section className="gf-panel" aria-labelledby={`progress-${list.id}`}>
      <div className="gf-panel-head">
        <span className="gf-panel-title" id={`progress-${list.id}`}>{list.title}</span>
        <span className="progress-move">{list.before ?? "?"} → {list.now}</span>
      </div>
      <div className="gf-panel-body progress-body">
        <Entries title="New" count={list.new_count} entries={list.new} tone="warn" />
        <Entries title="Gone" count={list.gone_count} entries={list.gone} tone="good"
          help="No longer found: cleaned up, decided, or no longer matching a rule." />
        {list.changed.length > 0 && (
          <div>
            <h3 className="progress-h">More or fewer overlaps ({list.changed.length})</h3>
            <ul className="progress-items">
              {list.changed.map((e) => <li key={e.key}><Title entry={e} /> <span className="progress-move">{e.before} → {e.now}</span></li>)}
            </ul>
          </div>
        )}
        {list.note && <p className="gf-help">{list.note}</p>}
        {list.link && <a href={list.link}>Open the list →</a>}
      </div>
    </section>
  );
}

function Entries({ title, count, entries, tone, help }: { title: string; count: number; entries: ProgressEntry[]; tone: string; help?: string }) {
  const [all, setAll] = useState(false);
  if (!count) return null;
  const shown = all ? entries : entries.slice(0, SHOWN);
  return (
    <div>
      <h3 className="progress-h"><span className="gf-chip" data-tone={tone}>{title}</span> {count.toLocaleString()}</h3>
      {help && <p className="gf-help">{help}</p>}
      <ul className="progress-items">
        {shown.map((e) => <li key={e.key}><Title entry={e} />{e.ignored && <span className="gf-chip">ignored</span>}</li>)}
      </ul>
      {entries.length > SHOWN && <button type="button" className="gf-btn" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${entries.length}`}</button>}
      {count > entries.length && <p className="gf-help">{plural(count - entries.length, "more")} not listed; <code>python -m backend.lookup progress --json</code> lists them.</p>}
    </div>
  );
}

function Title({ entry }: { entry: ProgressEntry }) {
  return entry.link ? <a className="progress-title" href={entry.link}>{entry.title}</a> : <span className="progress-title">{entry.title}</span>;
}

function History({ answer }: { answer: ProgressAnswer }) {
  const rows = [...answer.history].reverse();
  const sum = (counts: Record<string, number>, ids: string[]) => ids.reduce((n, id) => n + (counts[id] ?? 0), 0);
  return (
    <section className="gf-panel" aria-labelledby="progress-history">
      <div className="gf-panel-head"><span className="gf-panel-title" id="progress-history">Past checks</span></div>
      <div className="gf-panel-body progress-table-wrap">
        <table className="progress-table">
          <thead><tr><th scope="col">Checked</th><th scope="col">Clean-up items</th><th scope="col">Overlapping pairs</th><th scope="col">Copy groups</th></tr></thead>
          <tbody>
            {rows.map((h) => (
              <tr key={h.at}>
                <td>{new Date(h.at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}</td>
                <td>{sum(h.counts, WASTE_LISTS)}</td><td>{h.counts.pairs ?? "–"}</td><td>{h.counts.copy_groups ?? "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

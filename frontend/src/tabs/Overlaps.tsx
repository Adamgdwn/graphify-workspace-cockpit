import { useCallback, useEffect, useMemo, useState } from "react";
import { apiErrorMessage, apiFetch } from "../api/client";
import { Suggestions } from "../components/Suggestions";
import "./overlaps.css";

// Project pairs (plan slice M5): GET /pairs, GET /pairs/detail, PUT /pairs/relation and /pairs/decision.

type Detected = "copied" | "same_project" | "separate";
type Decision = "take" | "leave" | "later" | "one_copy" | "keep_both" | "ignore";
type DecisionRecord = { decision: Decision; note?: string; at?: string } | null | undefined;

interface PairRow {
  a: string; b: string; detected: Detected; relation: "replaces" | "separate" | null;
  keeper: string | null; overlaps: number; methods: Record<string, number>; decided: number;
}
interface WithinRow { project: string; overlaps: number; methods: Record<string, number>; decided: number }
interface Mention { path: string; line: number; text: string }
interface GapFile {
  path: string; lines: number | null; category: string;
  same_name_in_keeper: string[]; similar_in_keeper: { path: string; method: string; score: number }[];
}
interface GapArea {
  area: string; role: "feature" | "support" | "docs"; kind: "missing" | "partly"; category: string;
  files_count: number; lines: number; in_keeper: number; files: GapFile[]; mentions: Mention[]; decision: DecisionRecord;
}
interface LeftBehind { path: string; area: string; role: string; state: "left_behind_change" | "changed_in_both"; lines: number | null; decision: DecisionRecord }
interface SharedItem { fingerprint: string; method: string; score: number; [repo: string]: unknown }
interface SharedArea { area: string; count: number; methods: Record<string, number>; items: SharedItem[]; decision: DecisionRecord }
interface LocalWork {
  compared_at: string; commit: string; behind: number; unpushed: number;
  only_here: { path: string }[]; only_here_count: number; differs: { path: string }[]; differs_count: number;
  matches_compared: number; deleted: number;
}
interface PairDetail {
  a: string; b: string; decided: number;
  relation: {
    kind: "replaces" | "separate" | "same_project" | "within"; detected: Detected | "within"; set_by_owner: boolean; why: string;
    keeper?: string; retiring?: string | null; split?: { commit: string; date: string; subject: string };
    plain?: string[];
  };
  keeper?: string; retiring?: string;
  lines_up?: { files: number; by_state: Record<string, number>; areas: { area: string; files: number }[] };
  gaps?: GapArea[]; changes_left_behind?: LeftBehind[]; only_in_keeper?: number;
  shared?: SharedArea[];
  local: Record<string, LocalWork>;
}

const RELATION_WORDS: Record<Detected, string> = {
  copied: "One started as a copy of the other",
  same_project: "Copies of one project",
  separate: "No shared history",
};
const STATE_WORDS: Record<string, string> = {
  same: "the same", moved: "moved", newer_in_keeper: "newer in the keeper",
  left_behind_change: "changed only here", changed_in_both: "changed in both",
};
const REPLACING_CHOICES: [Decision, string][] = [["take", "Bring across"], ["leave", "Leave behind"], ["later", "Decide later"], ["ignore", "Ignore"]];
const SEPARATE_CHOICES: [Decision, string][] = [["one_copy", "Keep one copy"], ["keep_both", "Keep both"], ["ignore", "Ignore"]];

function pairFromHash(): [string, string] | null {
  const [page, a, b] = window.location.hash.slice(1).split("/");
  return page === "overlaps" && a && b ? [decodeURIComponent(a), decodeURIComponent(b)] : null;
}

function shortPath(path: string): string {
  const parts = path.split("/");
  return parts.length > 3 ? `…/${parts.slice(-3).join("/")}` : path;
}

function plural(n: number, word: string): string {
  return `${n.toLocaleString()} ${word}${n === 1 ? "" : "s"}`;
}

// How each finding method reads in a count: "3 identical files", "1 similar document".
const METHOD_WORDS: Record<string, string> = {
  exact_file: "identical file", exact_section: "identical section", token_clone: "copied code block",
  near_duplicate: "near-duplicate", semantic: "similar meaning", document_copy: "identical document",
  document_near: "similar document",
};

function methodCounts(methods: Record<string, number>): string {
  return Object.entries(methods).map(([m, n]) => (METHOD_WORDS[m] ? plural(n, METHOD_WORDS[m]) : `${n} ${m.replace(/_/g, " ")}`)).join(", ");
}

export function Overlaps() {
  const [pairs, setPairs] = useState<PairRow[] | null>(null);
  const [within, setWithin] = useState<WithinRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<[string, string] | null>(pairFromHash);
  const [detail, setDetail] = useState<PairDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch("/pairs")
      .then(async (r) => (r.ok ? r.json() : Promise.reject(await apiErrorMessage(r, "Could not list the project pairs"))))
      .then((d: { pairs: PairRow[]; within?: WithinRow[] }) => {
        const inside = d.within ?? [];
        setPairs(d.pairs);
        setWithin(inside);
        setChosen((current) => current ?? (d.pairs[0] ? [d.pairs[0].a, d.pairs[0].b] : inside[0] ? [inside[0].project, inside[0].project] : null));
      })
      .catch((e) => setError(String(e)));
  }, []);

  const loadDetail = useCallback((pair: [string, string]) => {
    setLoading(true);
    setDetailError(null);
    apiFetch(`/pairs/detail?a=${encodeURIComponent(pair[0])}&b=${encodeURIComponent(pair[1])}`)
      .then(async (r) => (r.ok ? r.json() : Promise.reject(await apiErrorMessage(r, "Could not compare the two projects"))))
      .then((d: PairDetail) => setDetail(d))
      .catch((e) => { setDetail(null); setDetailError(String(e)); })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (chosen) loadDetail(chosen);
  }, [chosen, loadDetail]);

  function choose(pair: { a: string; b: string }) {
    setChosen([pair.a, pair.b]);
    window.history.replaceState(null, "", `#overlaps/${encodeURIComponent(pair.a)}/${encodeURIComponent(pair.b)}`);
  }

  async function setRelation(relation: "replaces" | "separate" | null, keeper: string | null) {
    if (!chosen) return;
    const r = await apiFetch("/pairs/relation", {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ a: chosen[0], b: chosen[1], relation, keeper }),
    });
    if (!r.ok) { setDetailError(await apiErrorMessage(r, "Could not save the choice")); return; }
    setPairs((rows) => rows?.map((p) => (samePair(p, chosen) ? { ...p, relation, keeper } : p)) ?? rows);
    loadDetail(chosen);
  }

  async function decide(item: string, decision: Decision | null) {
    if (!chosen || !detail) return;
    const r = await apiFetch("/pairs/decision", {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ a: chosen[0], b: chosen[1], item, decision }),
    });
    if (!r.ok) { setDetailError(await apiErrorMessage(r, "Could not save the decision")); return; }
    const record: DecisionRecord = decision ? { decision } : null;
    setDetail((d) => (d ? withDecision(d, item, record) : d));
    const decided = countDecided(withDecision(detail, item, record));
    if (chosen[0] === chosen[1]) setWithin((rows) => rows.map((w) => (w.project === chosen[0] ? { ...w, decided } : w)));
    else setPairs((rows) => rows?.map((p) => (samePair(p, chosen) ? { ...p, decided } : p)) ?? rows);
  }

  return (
    <div className="gf-page overlaps-page">
      <div className="gf-page-head">
        <div>
          <h1>Overlaps and gaps</h1>
          <p>Projects that share history or files, and files repeated inside one project. Choose one to see where they line up, what only one of them has, and what to decide.</p>
        </div>
      </div>
      {error && <p className="gf-message" data-tone="danger">{error}</p>}
      {!pairs && !error && <p className="gf-message" role="status">Finding which projects share files. This takes a few seconds.</p>}
      {pairs && pairs.length === 0 && within.length === 0 && (
        <p className="gf-message">No projects share history or files yet. Build the index on <a href="#findings">Findings →</a>, then come back.</p>
      )}
      {pairs && pairs.length > 0 && <PairList pairs={pairs} chosen={chosen} onChoose={choose} />}
      {within.length > 0 && <WithinList rows={within} chosen={chosen} onChoose={(project) => choose({ a: project, b: project })} />}
      {loading && <p className="gf-message" role="status">{chosen && chosen[0] === chosen[1] ? "Reading what repeats inside the project." : "Comparing the two projects. This reads both projects' git history and takes a few seconds."}</p>}
      {detailError && <p className="gf-message" data-tone="danger">{detailError}</p>}
      {detail && !loading && <PairView detail={detail} onRelation={setRelation} onDecide={decide} />}
    </div>
  );
}

function samePair(p: { a: string; b: string }, pair: [string, string]): boolean {
  return (p.a === pair[0] && p.b === pair[1]) || (p.a === pair[1] && p.b === pair[0]);
}

function withDecision(d: PairDetail, item: string, record: DecisionRecord): PairDetail {
  const [kind, name] = [item.slice(0, item.indexOf(":")), item.slice(item.indexOf(":") + 1)];
  return {
    ...d,
    gaps: d.gaps?.map((g) => (kind === "area" && g.area === name ? { ...g, decision: record } : g)),
    shared: d.shared?.map((s) => (kind === "area" && s.area === name ? { ...s, decision: record } : s)),
    changes_left_behind: d.changes_left_behind?.map((c) => (kind === "file" && c.path === name ? { ...c, decision: record } : c)),
  };
}

function countDecided(d: PairDetail): number {
  return [...(d.gaps ?? []), ...(d.shared ?? []), ...(d.changes_left_behind ?? [])].filter((x) => x.decision).length;
}

function PairList({ pairs, chosen, onChoose }: { pairs: PairRow[]; chosen: [string, string] | null; onChoose: (p: PairRow) => void }) {
  const [all, setAll] = useState(false);
  const shown = all ? pairs : pairs.slice(0, 8);
  return (
    <section className="gf-panel" aria-labelledby="pairs-title">
      <div className="gf-panel-head"><span className="gf-panel-title" id="pairs-title">Pairs</span>
        <span className="overlaps-muted">{plural(pairs.length, "pair")}, most shared first</span></div>
      <table className="overlaps-table">
        <thead><tr><th>Projects</th><th>How they relate</th><th className="num">Overlaps</th><th className="num">Decided</th></tr></thead>
        <tbody>
          {shown.map((p) => {
            const selected = chosen !== null && samePair(p, chosen);
            return (
              <tr key={`${p.a}|${p.b}`} className={selected ? "is-selected" : undefined}>
                <td><button type="button" className="overlaps-pair" aria-pressed={selected} onClick={() => onChoose(p)}>{p.a} <span aria-hidden="true">·</span> {p.b}</button></td>
                <td>{p.relation === "replaces" ? `${p.keeper} is kept (your choice)` : p.relation === "separate" ? "Separate (your choice)" : RELATION_WORDS[p.detected]}</td>
                <td className="num">{p.overlaps.toLocaleString()}</td>
                <td className="num">{p.decided || "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {pairs.length > 8 && (
        <div className="gf-panel-body overlaps-more">
          <button type="button" className="gf-btn" onClick={() => setAll(!all)}>{all ? "Show fewer pairs" : `Show all ${pairs.length} pairs`}</button>
        </div>
      )}
    </section>
  );
}

function WithinList({ rows, chosen, onChoose }: { rows: WithinRow[]; chosen: [string, string] | null; onChoose: (project: string) => void }) {
  return (
    <section className="gf-panel" aria-labelledby="within-title">
      <div className="gf-panel-head"><span className="gf-panel-title" id="within-title">Inside one project</span>
        <span className="overlaps-muted">files that repeat within one project or document folder</span></div>
      <table className="overlaps-table">
        <thead><tr><th>Project</th><th>What repeats</th><th className="num">Overlaps</th><th className="num">Decided</th></tr></thead>
        <tbody>
          {rows.map((w) => {
            const selected = chosen !== null && chosen[0] === w.project && chosen[1] === w.project;
            return (
              <tr key={w.project} className={selected ? "is-selected" : undefined}>
                <td><button type="button" className="overlaps-pair" aria-pressed={selected} onClick={() => onChoose(w.project)}>{w.project}</button></td>
                <td>{methodCounts(w.methods)}</td>
                <td className="num">{w.overlaps.toLocaleString()}</td>
                <td className="num">{w.decided || "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

function PairView({ detail, onRelation, onDecide }: {
  detail: PairDetail; onRelation: (r: "replaces" | "separate" | null, keeper: string | null) => void;
  onDecide: (item: string, decision: Decision | null) => void;
}) {
  const { relation } = detail;
  const fixed = relation.kind === "within" || (relation.plain?.length ?? 0) > 0;  // nothing in git to choose between
  return (
    <>
      <section className="gf-panel" aria-labelledby="relation-title">
        <div className="gf-panel-head"><span className="gf-panel-title" id="relation-title">How they relate</span></div>
        <div className="gf-panel-body overlaps-relation">
          <p className="overlaps-lead">
            {relation.kind === "replaces" ? <><strong>{relation.keeper}</strong> is kept; <strong>{relation.retiring}</strong> retires.</>
              : relation.kind === "within" ? <>Files repeated inside <strong>{detail.a}</strong>.</>
              : relation.kind === "separate" ? <>{detail.a} and {detail.b} are separate projects.</>
              : <>{detail.a} and {detail.b} are copies of one project.</>}
          </p>
          <p className="overlaps-muted">{relation.why}{relation.split ? `. They split at ${relation.split.commit.slice(0, 8)} on ${relation.split.date}: “${relation.split.subject}”.` : "."}</p>
          {!fixed && <div className="overlaps-actions">
            {relation.kind === "replaces" && <button type="button" className="gf-btn" onClick={() => onRelation("replaces", relation.retiring ?? null)}>Keep {relation.retiring} instead</button>}
            {relation.kind !== "separate" && <button type="button" className="gf-btn" onClick={() => onRelation("separate", null)}>Mark as separate projects</button>}
            {relation.kind === "separate" && [detail.a, detail.b].map((keeper) => (
              <button key={keeper} type="button" className="gf-btn" onClick={() => onRelation("replaces", keeper)}>Keep {keeper}, retire the other</button>
            ))}
            {relation.set_by_owner && <button type="button" className="gf-btn" onClick={() => onRelation(null, null)}>Go back to what git shows</button>}
          </div>}
        </div>
      </section>
      {relation.kind === "replaces" && <Replacing detail={detail} onDecide={onDecide} />}
      {(relation.kind === "separate" || relation.kind === "within") && <Shared detail={detail} onDecide={onDecide} />}
      {relation.kind === "same_project" && (
        <p className="gf-message">These folders hold the same project. Compare the copies on <a href="#findings">Findings → Working copies →</a></p>
      )}
      {Object.keys(detail.local).length > 0 && <LocalPanel detail={detail} />}
    </>
  );
}

function Choices({ choices, current, onPick, label }: {
  choices: [Decision, string][]; current: DecisionRecord; onPick: (d: Decision | null) => void; label: string;
}) {
  return (
    <div className="overlaps-choices" role="group" aria-label={label}>
      {choices.map(([value, words]) => {
        const on = current?.decision === value;
        return <button key={value} type="button" className="gf-btn" aria-pressed={on} onClick={() => onPick(on ? null : value)}>{words}</button>;
      })}
    </div>
  );
}

function Replacing({ detail, onDecide }: { detail: PairDetail; onDecide: (item: string, d: Decision | null) => void }) {
  const gaps = detail.gaps ?? [];
  const left = detail.changes_left_behind ?? [];
  const onlyHere = left.filter((c) => c.state === "left_behind_change");
  const both = left.filter((c) => c.state === "changed_in_both");
  const gapFiles = gaps.reduce((n, g) => n + g.files_count, 0);
  const groups = useMemo(() => (["feature", "support", "docs"] as const).map((role) => [role, gaps.filter((g) => g.role === role)] as const), [gaps]);
  return (
    <>
      <div className="gf-stats">
        <div className="gf-stat"><strong>{(detail.lines_up?.files ?? 0).toLocaleString()}</strong><span>files of {detail.retiring} already in {detail.keeper}</span></div>
        <div className="gf-stat"><strong>{gaps.length.toLocaleString()}</strong><span>areas only in {detail.retiring} ({plural(gapFiles, "file")})</span></div>
        <div className="gf-stat"><strong>{onlyHere.length.toLocaleString()}</strong><span>changes made only in {detail.retiring}</span></div>
        <div className="gf-stat"><strong>{detail.decided.toLocaleString()}</strong><span>decided</span></div>
      </div>
      <section className="gf-panel" aria-labelledby="gaps-title">
        <div className="gf-panel-head"><span className="gf-panel-title" id="gaps-title">Only in {detail.retiring}</span>
          <span className="overlaps-muted">features first, then tests and scripts, then documents</span></div>
        {gaps.length === 0 && <div className="gf-panel-body"><p className="overlaps-muted">Everything in {detail.retiring} is already in {detail.keeper}.</p></div>}
        {groups.map(([role, areas]) => areas.length > 0 && (
          <div key={role} className="overlaps-group">
            <h2>{role === "feature" ? "Features" : role === "support" ? "Tests, scripts and data" : "Documents"}</h2>
            <ul className="overlaps-areas">
              {areas.map((g) => <GapRow key={g.area} gap={g} keeper={detail.keeper ?? ""} pair={detail} onDecide={onDecide} />)}
            </ul>
          </div>
        ))}
      </section>
      {left.length > 0 && (
        <section className="gf-panel" aria-labelledby="left-title">
          <div className="gf-panel-head"><span className="gf-panel-title" id="left-title">Changes left behind</span>
            <span className="overlaps-muted">files both have, changed differently</span></div>
          <div className="gf-panel-body">
            <p className="overlaps-muted">{plural(onlyHere.length, "file")} changed only in {detail.retiring} since they split; {plural(both.length, "file")} changed in both, so compare them before choosing.</p>
            <ul className="overlaps-files">
              {onlyHere.map((c) => (
                <li key={c.path}>
                  <span className="gf-mono" title={c.path}>{shortPath(c.path)}</span>
                  <span className="gf-chip" data-tone="warn">changed only in {detail.retiring}</span>
                  <Choices choices={REPLACING_CHOICES} current={c.decision} label={`Decision for ${c.path}`} onPick={(d) => onDecide(`file:${c.path}`, d)} />
                  <div className="overlaps-suggest"><Suggestions itemRef={{ a: detail.a, b: detail.b, item: `file:${c.path}` }} choice={c.decision?.decision ?? null} /></div>
                </li>
              ))}
            </ul>
            {both.length > 0 && (
              <details className="gf-details">
                <summary>Show the {plural(both.length, "file")} changed in both</summary>
                <ul className="overlaps-files">
                  {both.map((c) => (
                    <li key={c.path}>
                      <span className="gf-mono" title={c.path}>{shortPath(c.path)}</span>
                      <Choices choices={REPLACING_CHOICES} current={c.decision} label={`Decision for ${c.path}`} onPick={(d) => onDecide(`file:${c.path}`, d)} />
                      <div className="overlaps-suggest"><Suggestions itemRef={{ a: detail.a, b: detail.b, item: `file:${c.path}` }} choice={c.decision?.decision ?? null} /></div>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        </section>
      )}
      {detail.lines_up && (
        <section className="gf-panel" aria-labelledby="up-title">
          <div className="gf-panel-head"><span className="gf-panel-title" id="up-title">Lines up</span></div>
          <div className="gf-panel-body">
            <p className="overlaps-muted">
              {Object.entries(detail.lines_up.by_state).map(([s, n]) => `${n.toLocaleString()} ${STATE_WORDS[s] ?? s}`).join(", ")}.
              {" "}{plural(detail.only_in_keeper ?? 0, "file")} exist only in {detail.keeper}.
            </p>
            <details className="gf-details">
              <summary>Show by area</summary>
              <ul className="overlaps-plain">{detail.lines_up.areas.map((a) => <li key={a.area}><span className="gf-mono">{a.area}</span> {plural(a.files, "file")}</li>)}</ul>
            </details>
          </div>
        </section>
      )}
    </>
  );
}

function GapRow({ gap, keeper, pair, onDecide }: {
  gap: GapArea; keeper: string; pair: { a: string; b: string }; onDecide: (item: string, d: Decision | null) => void;
}) {
  return (
    <li className="overlaps-area">
      <div className="overlaps-area-head">
        <div>
          <strong className="gf-mono">{gap.area}</strong>{" "}
          <span className="gf-chip" data-tone={gap.kind === "missing" ? "danger" : "warn"}>{gap.kind === "missing" ? `not in ${keeper}` : `partly in ${keeper}`}</span>
          <div className="overlaps-muted">{plural(gap.files_count, "file")}{gap.lines ? `, ${gap.lines.toLocaleString()} lines` : ""}{gap.in_keeper ? `; ${plural(gap.in_keeper, "other file")} of this area already in ${keeper}` : ""}</div>
        </div>
        <Choices choices={REPLACING_CHOICES} current={gap.decision} label={`Decision for ${gap.area}`} onPick={(d) => onDecide(`area:${gap.area}`, d)} />
      </div>
      <Suggestions itemRef={{ a: pair.a, b: pair.b, item: `area:${gap.area}` }} choice={gap.decision?.decision ?? null} />
      {gap.mentions.length > 0 && (
        <ul className="overlaps-mentions" aria-label={`Where ${keeper}'s documents name ${gap.area}`}>
          {gap.mentions.map((m) => (
            <li key={`${m.path}:${m.line}`}><span className="gf-mono" title={`${m.path}:${m.line}`}>{shortPath(m.path)}:{m.line}</span> <q>{m.text}</q></li>
          ))}
        </ul>
      )}
      <details className="gf-details">
        <summary>Show the {plural(gap.files_count, "file")}</summary>
        <ul className="overlaps-files">
          {gap.files.map((f) => (
            <li key={f.path}>
              <span className="gf-mono" title={f.path}>{shortPath(f.path)}</span>
              {f.same_name_in_keeper[0] && <span className="overlaps-muted">same name in {keeper}: <span className="gf-mono" title={f.same_name_in_keeper[0]}>{shortPath(f.same_name_in_keeper[0])}</span></span>}
              {f.similar_in_keeper[0] && <span className="overlaps-muted">partly copied into <span className="gf-mono" title={f.similar_in_keeper[0].path}>{shortPath(f.similar_in_keeper[0].path)}</span></span>}
            </li>
          ))}
        </ul>
      </details>
    </li>
  );
}

function Shared({ detail, onDecide }: { detail: PairDetail; onDecide: (item: string, d: Decision | null) => void }) {
  const shared = detail.shared ?? [];
  const inside = detail.a === detail.b;
  const repos = inside ? [detail.a] : [detail.a, detail.b];
  return (
    <section className="gf-panel" aria-labelledby="shared-title">
      <div className="gf-panel-head"><span className="gf-panel-title" id="shared-title">{inside ? "What repeats" : "What they share"}</span>
        <span className="overlaps-muted">by area in {detail.a}</span></div>
      {shared.length === 0 && <div className="gf-panel-body"><p className="overlaps-muted">{inside ? "The last scan found nothing repeated inside this project." : "The last scan found nothing these two share."}</p></div>}
      <ul className="overlaps-areas">
        {shared.map((s) => (
          <li key={s.area} className="overlaps-area">
            <div className="overlaps-area-head">
              <div>
                <strong className="gf-mono">{s.area}</strong>
                <div className="overlaps-muted">{methodCounts(s.methods)}</div>
              </div>
              <Choices choices={SEPARATE_CHOICES} current={s.decision} label={`Decision for ${s.area}`} onPick={(d) => onDecide(`area:${s.area}`, d)} />
            </div>
            <Suggestions itemRef={{ a: detail.a, b: detail.b, item: `area:${s.area}` }} choice={s.decision?.decision ?? null} />
            <details className="gf-details">
              <summary>Show the {plural(s.count, "item")}</summary>
              <ul className="overlaps-files">
                {s.items.map((item) => (
                  <li key={item.fingerprint}>
                    {repos.map((repo) => ((item[repo] as { path: string }[]) ?? []).map((loc) => (
                      <span key={repo + loc.path} className="gf-mono" title={`${repo}: ${loc.path}`}>{inside ? "" : `${repo}: `}{shortPath(loc.path)}</span>
                    )))}
                    <span className="overlaps-muted">{METHOD_WORDS[item.method] ?? item.method.replace(/_/g, " ")} {item.score.toFixed(2)}</span>
                  </li>
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ul>
    </section>
  );
}

function LocalPanel({ detail }: { detail: PairDetail }) {
  return (
    <section className="gf-panel" aria-labelledby="local-title">
      <div className="gf-panel-head"><span className="gf-panel-title" id="local-title">Only on this machine</span></div>
      <div className="gf-panel-body overlaps-local">
        {Object.entries(detail.local).map(([name, w]) => {
          const quiet = !w.only_here_count && !w.differs_count && !w.unpushed;
          return (
            <div key={name}>
              <h2>{name}</h2>
              <p className="overlaps-muted">
                Compared at {w.compared_at} ({w.commit.slice(0, 8)}).
                {w.behind ? ` This copy is ${plural(w.behind, "commit")} behind it` : ""}{w.behind && w.unpushed ? " and" : w.behind ? "." : ""}
                {w.unpushed ? ` ${plural(w.unpushed, "commit")} here ${w.unpushed === 1 ? "is" : "are"} not pushed.` : ""}
              </p>
              {quiet ? <p className="overlaps-muted">Nothing here that the compared version lacks.</p> : (
                <>
                  <p>{plural(w.only_here_count, "file")} exist only here; {plural(w.differs_count, "file")} differ from the compared version
                    {w.behind ? " (some may be older drafts, because this copy is behind)" : ""}. {plural(w.matches_compared, "uncommitted file")} match it.</p>
                  {(w.only_here_count > 0 || w.differs_count > 0) && (
                    <details className="gf-details">
                      <summary>Show the files</summary>
                      <ul className="overlaps-plain">
                        {w.only_here.map((f) => <li key={"o" + f.path}><span className="gf-chip" data-tone="danger">only here</span> <span className="gf-mono" title={f.path}>{shortPath(f.path)}</span></li>)}
                        {w.differs.map((f) => <li key={"d" + f.path}><span className="gf-chip" data-tone="warn">differs</span> <span className="gf-mono" title={f.path}>{shortPath(f.path)}</span></li>)}
                      </ul>
                    </details>
                  )}
                </>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}

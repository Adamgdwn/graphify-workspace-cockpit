import { useCallback, useEffect, useState } from "react";
import { Suggestions } from "../components/Suggestions";
import { saveWasteChoice } from "../domain/suggestions";
import { loadWaste, type KindId, type Sure, type WasteItem, type WasteKind, type WasteList } from "../domain/waste";
import "./waste.css";

// The clean-up list (plan slice M6): GET /waste, the same answer as `python -m backend.lookup waste`.
// Each item has options with cost and benefit and the owner's choice (slice M7); ignored items are set apart.

const SURE_TONE: Record<Sure, string> = { sure: "good", likely: "warn", "worth a look": "info" };
const SURE_ORDER: Sure[] = ["sure", "likely", "worth a look"];
const WHAT_IT_MEANS: Record<KindId, string> = {
  generated: "Files git does not need: they can be rebuilt, or the project's own .gitignore leaves them out.",
  copies: "Copies of a chosen project and its extra worktrees. Ones holding work found nowhere else come first.",
  orphan_documents: "Documents no other file in the project names. Old ones may be ready to archive.",
  orphan_code: "Code files no import, script or config names.",
  uncalled: "Functions whose name appears nowhere else in the project's code. A framework or another project may still call them, so check before removing.",
};
const SHOWN = 15;

function plural(n: number, word: string): string {
  return `${n.toLocaleString()} ${word}${n === 1 ? "" : "s"}`;
}

function size(bytes: number): string {
  const units: [string, number][] = [["GB", 2 ** 30], ["MB", 2 ** 20], ["KB", 2 ** 10]];
  const [unit, step] = units.find(([, s]) => bytes >= s) ?? ["bytes", 1];
  return step === 1 ? `${bytes} bytes` : `${(bytes / step).toFixed(1)} ${unit}`;
}

function checkedAt(stamp: string): string {
  const when = new Date(stamp);
  return Number.isNaN(when.getTime()) ? stamp : when.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

export function Waste() {
  const [list, setList] = useState<WasteList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  const load = useCallback((refresh: boolean) => {
    setChecking(true);
    setError(null);
    loadWaste(refresh).then(setList).catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setChecking(false));
  }, []);

  useEffect(() => { load(false); }, [load]);

  const choose = useCallback(async (key: string, choice: string | null) => {
    try {
      await saveWasteChoice(key, choice);
      setList(await loadWaste(false));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  const names = list?.projects.map((p) => p.name) ?? [];
  return (
    <div className="gf-page waste-page">
      <div className="gf-page-head">
        <div>
          <h1>Clean-up</h1>
          <p>Things in your chosen folders that may be waste: build output kept in git, stale copies, and documents,
            code files and functions nothing uses. Each one says why it is listed and how sure the check is, with
            options and their cost and benefit. The cockpit only reports: removing anything stays with you.</p>
        </div>
      </div>
      {error && <p className="gf-message" data-tone="danger">{error}{error.includes("Scope") && <> <a href="#scope">Choose folders →</a></>}</p>}
      {!list && !error && <p className="gf-message" role="status">Checking the chosen folders. This reads each project's files and git history and can take a few seconds.</p>}
      {list && (
        <>
          <div className="waste-checked">
            <span>{names.length ? `Checked ${names.join(", ")}` : "No git project in the chosen folders"} · {checkedAt(list.checked_at)}, {list.seconds} s</span>
            <button type="button" className="gf-btn" onClick={() => load(true)} disabled={checking}>{checking ? "Checking…" : "Check again"}</button>
            <a href="#scope">Change folders</a>
          </div>
          <nav className="gf-stats waste-stats" aria-label="Kinds of waste">
            {list.kinds.map((k) => (
              <a key={k.kind} className="gf-stat" href={`#waste`} onClick={(e) => { e.preventDefault(); document.getElementById(`waste-${k.kind}`)?.scrollIntoView({ behavior: "smooth" }); }}>
                <strong>{k.count.toLocaleString()}</strong><span>{k.title}</span>
              </a>
            ))}
          </nav>
          {list.kinds.map((k) => <KindPanel key={k.kind} kind={k} many={names.length > 1} onChoose={choose} />)}
          {list.not_read > 0 && <p className="gf-help">{plural(list.not_read, "text file")} could not be read (too large, binary or cloud-only) and were not checked for names.</p>}
        </>
      )}
    </div>
  );
}

type Choose = (key: string, choice: string | null) => Promise<void>;

function KindPanel({ kind, many, onChoose }: { kind: WasteKind; many: boolean; onChoose: Choose }) {
  const [all, setAll] = useState(false);
  const [showIgnored, setShowIgnored] = useState(false);
  const shown = all ? kind.items : kind.items.slice(0, SHOWN);
  return (
    <section className="gf-panel" id={`waste-${kind.kind}`} aria-labelledby={`waste-${kind.kind}-title`}>
      <div className="gf-panel-head">
        <span className="gf-panel-title" id={`waste-${kind.kind}-title`}>{kind.title}</span>
        <span className="waste-counts">
          {kind.count === 0 ? (kind.ignored ? "none left" : "none found") : SURE_ORDER.filter((s) => kind.sure[s]).map((s) =>
            <span key={s} className="gf-chip" data-tone={SURE_TONE[s]}>{kind.sure[s]} {s}</span>)}
        </span>
      </div>
      <div className="gf-panel-body waste-body">
        <p className="waste-means">{WHAT_IT_MEANS[kind.kind]}</p>
        {shown.length > 0 && (
          <ul className="waste-items">
            {shown.map((item) => <ItemRow key={item.key} item={item} many={many} onChoose={onChoose} />)}
          </ul>
        )}
        {kind.items.length > SHOWN && (
          <button type="button" className="gf-btn" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${kind.items.length.toLocaleString()}`}</button>
        )}
        {kind.ignored > 0 && (
          <button type="button" className="gf-btn" aria-expanded={showIgnored} onClick={() => setShowIgnored(!showIgnored)}>
            {showIgnored ? "Hide ignored" : `Show ${plural(kind.ignored, "ignored item")}`}
          </button>
        )}
        {showIgnored && kind.ignored_items.length > 0 && (
          <ul className="waste-items waste-ignored" aria-label={`Ignored: ${kind.title}`}>
            {kind.ignored_items.map((item) => <ItemRow key={item.key} item={item} many={many} onChoose={onChoose} />)}
          </ul>
        )}
        {kind.more > 0 && <p className="gf-help">{plural(kind.more, "more item")} not listed here; <code>python -m backend.lookup waste --kind {kind.kind} --json</code> lists them.</p>}
        {kind.notes.map((note) => <p key={note} className="gf-help">{note}{note.includes("Stale copies") && <> <a href="#findings">Open Stale copies →</a></>}</p>)}
      </div>
    </section>
  );
}

function ItemRow({ item, many, onChoose }: { item: WasteItem; many: boolean; onChoose: Choose }) {
  const place = item.line ? `${item.path}:${item.line}` : item.path;
  const facts = [  // the reason already gives a group's file count and size
    item.size && item.kind !== "generated" ? size(item.size) : null,
    item.changed ? `Last changed ${item.changed}.` : null,
  ].filter(Boolean);
  return (
    <li className="waste-item">
      <div className="waste-item-head">
        <span className="gf-chip" data-tone={SURE_TONE[item.sure]}>{item.sure}</span>
        {item.holds_work && <span className="gf-chip" data-tone="danger">holds work</span>}
        {item.kind === "uncalled" || item.kind === "copies"
          ? <strong>{item.what}</strong>
          : <strong className="gf-mono waste-path" title={place}>{place}</strong>}
        {many && <span className="waste-project">{item.project}</span>}
        {item.choice && <span className="gf-chip" data-tone="good">You chose: {item.choice_label ?? item.choice}</span>}
        {!item.choice && item.suggested && <span className="gf-chip" data-tone="info">Suggested: {item.suggested_label ?? item.suggested}</span>}
      </div>
      {(item.kind === "uncalled" || item.kind === "copies") && <div className="gf-mono waste-path waste-sub" title={place}>{place}</div>}
      <p>{item.reason}{facts.length > 0 && <span className="waste-facts"> {facts.join(" ")}</span>}</p>
      {item.examples && item.examples.length > 0 && (
        <p className="waste-examples">{item.kind === "copies" ? "Other copies: " : "For example: "}
          {item.examples.map((e, i) => <span key={e}>{i > 0 && ", "}<span className="gf-mono">{e}</span></span>)}
        </p>
      )}
      {item.link && <a href={item.link}>See the copies on Stale copies →</a>}
      <Suggestions itemRef={{ waste: item.key }} choice={item.choice ?? null} onChoose={(id) => onChoose(item.key, id)} />
    </li>
  );
}

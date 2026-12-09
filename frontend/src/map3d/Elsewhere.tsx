// Similar items in the folders not chosen (plan: "The map as a working tool", slice M4).
// The server lists and compares (/map/elsewhere); this file only shows the answer.

export type ElsewhereSignal = "same_file" | "same_text" | "same_heading" | "same_name";

export type ElsewhereMatch = {
  there: string;
  here: string;
  also: number;
  how: ElsewhereSignal[];
  detail: string;
};

export type ElsewhereFolder = {
  folder: string;
  path: string;
  items: number;
  counts: Partial<Record<ElsewhereSignal, number>>;
  matches: ElsewhereMatch[];
  more: number;
  stopped: boolean;
};

export type Elsewhere = {
  root: string;
  chosen: string[];
  checked: number;
  files_compared: number;
  items: number;
  folders: ElsewhereFolder[];
  common: number;
  stopped: string[];
  limit: number;
  seconds: number;
  checked_at?: string;
};

export type ElsewhereState = "loading" | "ready" | "none" | "error";

const SIGNAL_WORDS: Record<ElsewhereSignal, string> = {
  same_file: "identical",
  same_text: "shared text",
  same_heading: "shared headings",
  same_name: "same name",
};

const SHOWN_PER_FOLDER = 20;

function count(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString()} ${n === 1 ? one : many}`;
}

function countsText(folder: ElsewhereFolder): string {
  return (Object.keys(SIGNAL_WORDS) as ElsewhereSignal[])
    .filter((signal) => folder.counts[signal])
    .map((signal) => `${folder.counts[signal]} ${SIGNAL_WORDS[signal]}`)
    .join(", ");
}

function checkedWhen(iso?: string): string {
  if (!iso) return "";
  const when = new Date(iso);
  return Number.isNaN(when.getTime()) ? "" : when.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

/** The short line in the map's head: how many, or that the check is running. */
export function ElsewhereLine({ state, data, onOpen }: { state: ElsewhereState; data: Elsewhere | null; onOpen: () => void }) {
  if (state === "loading") return <span className="map3d-elsewhere-line" role="status">checking folders not chosen…</span>;
  if (state !== "ready" || !data) return null;
  return (
    <button type="button" className="map3d-linkbutton" onClick={onOpen}>
      {data.items ? `${count(data.items, "similar item")} elsewhere` : "nothing similar elsewhere"}
    </button>
  );
}

/** The section in the side panel's overview: the folders with the most, and a way to see all. */
export function ElsewhereSummary({ state, data, onOpen }: { state: ElsewhereState; data: Elsewhere | null; onOpen: () => void }) {
  return (
    <>
      <h3>Similar in folders not chosen</h3>
      {state === "loading" && <p className="gf-help" role="status">Checking the other folders on Scope… this takes a few seconds, longer the first time.</p>}
      {state === "none" && <p className="gf-help">Save folders on Scope to check the others.</p>}
      {state === "error" && <p className="gf-help">The other folders could not be checked.</p>}
      {state === "ready" && data && (
        <>
          <p className="gf-help">
            {data.items
              ? `${count(data.items, "file")} in ${count(data.folders.length, "folder")} of the ${data.checked} not chosen look like files here.`
              : `Nothing in the ${data.checked} folders not chosen looks like the files here.`}
          </p>
          {data.folders.length > 0 && (
            <ul className="map3d-list">
              {data.folders.slice(0, 5).map((folder) => (
                <li key={folder.folder}>
                  <button type="button" onClick={onOpen}>{folder.folder}</button>
                  <span>{count(folder.items, "item")}</span>
                </li>
              ))}
            </ul>
          )}
          <button type="button" className="map3d-linkbutton" onClick={onOpen}>
            {data.items ? "See every match →" : "How this was checked →"}
          </button>
        </>
      )}
    </>
  );
}

/** The full answer: each folder, then each file there with its closest file here. */
export function ElsewherePanel({ data, checking, onRecheck }: { data: Elsewhere; checking: boolean; onRecheck: () => void }) {
  const when = checkedWhen(data.checked_at);
  return (
    <>
      <h2>Similar in folders not chosen</h2>
      <p className="map3d-sub">
        Compared with {data.chosen.join(", ") || "the chosen folders"}
        {when ? ` · checked ${when}` : ""} ·{" "}
        <button type="button" className="map3d-linkbutton" onClick={onRecheck} disabled={checking}>
          {checking ? "Checking…" : "Check again"}
        </button>
      </p>
      <p className="map3d-text">
        Each file elsewhere is listed once, with the file here it is closest to: identical bytes first, then shared
        paragraphs, two or more shared headings, then the same distinctive file name.
      </p>
      {data.folders.map((folder) => (
        <section className="map3d-elsewhere-folder" key={folder.folder} aria-label={folder.folder}>
          <h3 className="gf-mono">{folder.folder}</h3>
          <p className="map3d-sub">{count(folder.items, "item")}: {countsText(folder)}</p>
          <ul className="map3d-elsewhere-matches">
            {folder.matches.slice(0, SHOWN_PER_FOLDER).map((match) => (
              <li key={`${match.there}|${match.here}`}>
                <span className="gf-mono">{match.there}</span>
                <span className="map3d-elsewhere-here">
                  like <span className="gf-mono">{match.here}</span>
                  {match.also ? ` and ${count(match.also, "other file")} here` : ""} · {match.detail}
                </span>
              </li>
            ))}
          </ul>
          {folder.matches.length + folder.more > SHOWN_PER_FOLDER && (
            <p className="gf-help">
              {count(folder.matches.length + folder.more - SHOWN_PER_FOLDER, "more file")} in this folder; the agent command <span className="gf-mono">lookup elsewhere</span> lists {folder.more ? `the first ${folder.matches.length}` : "them all"}.
            </p>
          )}
        </section>
      ))}
      <p className="gf-help">
        {count(data.files_compared, "file")} listed in {data.checked} folders in {data.seconds} s.
        {data.common ? ` ${count(data.common, "file")} matched only on common names, headings or text, or on one heading, and ${data.common === 1 ? "is" : "are"} not listed.` : ""}
        {data.stopped.length ? ` Listing stopped after ${data.limit.toLocaleString()} files in ${data.stopped.join(", ")}.` : ""}
        {" "}Cloud-only files are never opened; matching by meaning is not part of this check.
      </p>
    </>
  );
}

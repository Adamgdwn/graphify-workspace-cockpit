import { useEffect } from "react";

interface HelpModalProps {
  open: boolean;
  onClose: () => void;
}

// Keep in step with the header and the More menu (components/GuideNav.tsx).
const SECTIONS = [
  {
    title: "What Graphify does",
    body: "It reads your projects and documents and shows where they overlap, what only one of them has, which copies have gone stale and what nothing uses, so you can decide what to keep. Your agents use the same index for quick lookups. Graphify reports only: it does not move, merge or delete your files, and building a code map writes nothing into the folders you choose.",
  },
  {
    title: "Start here",
    body: "One search box and the two jobs: Overlaps and gaps, and Clean-up, each with a count and a link. The third card says how old the last document scan is; an old scan can hide changes. The fourth says what is new and what is gone since your last check.",
  },
  {
    title: "Overlaps and gaps",
    body: "Project pairs that share history or files, most shared first. Choose a pair to see which one is kept, what only the other has (features first), and changes made only in the one retiring. Mark each area Bring across, Leave behind, Decide later or Ignore; your choices are remembered. Under each item, Options, cost and benefit says what each choice costs and gains. Below the pairs, Inside one project lists files repeated within one project, and documents in your document folder that have the same or nearly the same text.",
  },
  {
    title: "Clean-up",
    body: "What may be waste in the folders you chose, one panel per kind: build output committed to git, stale copies and extra worktrees (ones holding work first), documents and code files nothing names, and functions nothing calls. Each item says why it is listed and how sure the check is; functions are only ever worth a look, because a framework or another project may call them. Check again runs it now; otherwise the answer is kept for an hour. Under each item, Options, cost and benefit lists what you could do, always including Ignore; Get options for this item asks your own Claude Code (or Codex) login, never an API key, to weigh the options against the item's files, and the answer is kept. Choose records your choice; ignored items move under Show ignored.",
  },
  {
    title: "Progress (under More)",
    body: "What is new and what is gone in the clean-up list, the overlapping project pairs and the copy groups since your last check, which pairs have more or fewer overlaps, and how many choices you recorded since. Gone means no longer found: cleaned up, decided, or no longer matching a rule. Mark as checked keeps today's lists as the starting point for next time; Past checks shows the counts of earlier checks.",
  },
  {
    title: "Stale copies (under More)",
    body: "Copies of one project in different folders: which copy to keep, which hold work the others lack, and which are behind. Mark the current copy or keep one on purpose. Further down: basic project checks and the list of overlapping files.",
  },
  {
    title: "Map",
    body: "The code map of the folders you chose under More → Scope. Drag to turn it, scroll to zoom, and click a point or a line to see what connects it. Projects outside the chosen folders sit on the outer ring. The map also checks the folders you did not choose for files like yours and says how many it found; open the count to see each match.",
  },
  {
    title: "Search",
    body: "One box for your indexed projects (files, functions, headings) and your documents: names and folders first, then words inside documents on this computer, with a snippet. Cloud-only files are never opened. Open a project result on the map, or a document's evidence map. Ask, under More, traces what a name calls, what calls it, or how two names connect. Ctrl+K opens Ask.",
  },
  {
    title: "More",
    body: "Evidence maps, Stale copies, Scan changes, Documents, Ask, Scope and Settings. Command Center, Decisions, Recommendations and Work Queue are older screens; Recommendations and Work Queue need the local AI service (Ollama). The AI button opens an assistant that reads what you are looking at; it cannot change anything.",
  },
];

export function HelpModal({ open, onClose }: HelpModalProps) {
  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="help-overlay" onClick={onClose} role="dialog" aria-modal="true" aria-label="Help">
      <div className="help-modal" onClick={(e) => e.stopPropagation()}>
        <div className="help-modal-header">
          <span className="help-modal-title">Graphify help</span>
          <button className="help-modal-close" onClick={onClose} aria-label="Close help">✕</button>
        </div>
        <div className="help-modal-body">
          {SECTIONS.map((s) => (
            <div key={s.title} className="help-section">
              <div className="help-section-title">{s.title}</div>
              <p className="help-section-body">{s.body}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

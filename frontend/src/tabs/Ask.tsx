import { useEffect, useRef, useState } from "react";
import { apiErrorMessage, apiFetch } from "../api/client";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { WorkingStatus } from "../components/WorkingStatus";
import type { ActiveCockpitContext } from "../domain/cockpitContext";

type Mode = "query" | "path" | "explain";

// Ask answers through the agents' lookup tools (backend/routes/ask.py): query searches the
// lookup index, explain traces a name both ways, path traces from one name to another.
interface EvidenceNode {
  label: string;
  handle: string;  // repo:path:line, what the Map opens
  repo: string;
  src: string;
  loc: string | null;
  kind: string | null;
  relation: string | null;
  direction: "in" | "out" | null;
  depth: number | null;
}

interface FollowUp {
  label: string;
  mode: Mode;
  question: string;
  node_a: string | null;
  node_b: string | null;
}

interface AskResponse {
  session_id: string;
  question: string;
  mode_used: Mode;
  status: "ok" | "ambiguous" | "nothing_found";
  answer: string;
  subject: string | null;  // the traced node's handle
  evidence: EvidenceNode[];
  suggestions: FollowUp[];
}

// What an evidence row relates to, so the Map can draw a line to it when it is not on the map:
// an explained name's subject, or a path step's neighbours on the path.
function evidenceAnchors(response: AskResponse, index: number): string[] {
  if (response.mode_used === "explain") return response.subject ? [response.subject] : [];
  if (response.mode_used === "path") {
    return [response.evidence[index - 1]?.handle, response.evidence[index + 1]?.handle].filter(Boolean) as string[];
  }
  return [];
}

const MODE_LABELS: Record<Mode, string> = {
  query: "Query",
  path: "Path",
  explain: "Explain",
};

const MODE_HINTS: Record<Mode, string> = {
  query: "Search names, paths and words across the indexed repositories",
  path: "Shortest chain of calls, imports or references between two names",
  explain: "What a name calls, imports or references, and what points to it",
};

interface AskProps {
  focusTrigger?: number;
  askRef?: React.MutableRefObject<HTMLTextAreaElement | null>;
  onEvidenceNavigate?: (context: ActiveCockpitContext) => void;
}

export function Ask({ focusTrigger = 0, askRef, onEvidenceNavigate }: AskProps) {
  const [question, setQuestion] = useState("");
  const [mode, setMode] = useState<Mode>("query");
  const [nodeA, setNodeA] = useState("");
  const [nodeB, setNodeB] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [response, setResponse] = useState<AskResponse | null>(null);
  const { addToast } = useToast();
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // Wire the shared ref so App can forward focus
  useEffect(() => {
    if (askRef) askRef.current = textareaRef.current;
  });

  // #ask/explain/<handle> (from Search) opens with that name explained.
  useEffect(() => {
    const [, linkMode, ...rest] = window.location.hash.slice(1).split("/");
    if (linkMode !== "explain" || !rest.length) return;
    let handle = "";
    try { handle = decodeURIComponent(rest.join("/")); } catch { return; }
    setMode("explain");
    setNodeA(handle);
    submit("", "explain", handle);
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps -- once, on arrival

  // Ctrl+K fires this
  useEffect(() => {
    if (focusTrigger > 0) {
      textareaRef.current?.focus();
    }
  }, [focusTrigger]);

  async function submit(q: string, m: Mode, a?: string, b?: string) {
    setLoading(true);
    setError(null);
    setResponse(null);
    try {
      const body: Record<string, string> = { question: q, mode: m };
      if (m === "path") {
        body.node_a = a ?? "";
        body.node_b = b ?? "";
      } else if (m === "explain") {
        body.node_a = a || q;
      }
      const res = await apiFetch(`/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        throw new Error(await apiErrorMessage(res));
      }
      setResponse(await res.json());
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setError(msg);
      addToast(msg, "error");
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    submit(question, mode, nodeA, nodeB);
  }

  function handleSuggestion(s: FollowUp) {
    setMode(s.mode);
    setQuestion(s.question);
    setNodeA(s.node_a ?? "");
    setNodeB(s.node_b ?? "");
    submit(s.question, s.mode, s.node_a ?? undefined, s.node_b ?? undefined);
  }

  return (
    <div className="ask-pane">
      <h2 className="ask-heading">Ask</h2>
      <p className="ask-subheading">Answers come from the lookup index: the same tools your agents use.</p>

      <form className="ask-form" onSubmit={handleSubmit}>
        <div className="ask-mode-row">
          {(["query", "path", "explain"] as Mode[]).map((m) => (
            <button
              key={m}
              type="button"
              className={`mode-btn${mode === m ? " active" : ""}`}
              onClick={() => setMode(m)}
            >
              {MODE_LABELS[m]}
            </button>
          ))}
        </div>
        <p className="ask-mode-hint">{MODE_HINTS[mode]}</p>

        {mode === "path" ? (
          <div className="ask-path-row">
            <input
              className="ask-node-input"
              placeholder="From node (e.g. FastAPI)"
              value={nodeA}
              onChange={(e) => setNodeA(e.target.value)}
              required
            />
            <span className="ask-path-arrow">→</span>
            <input
              className="ask-node-input"
              placeholder="To node (e.g. health)"
              value={nodeB}
              onChange={(e) => setNodeB(e.target.value)}
              required
            />
          </div>
        ) : mode === "explain" ? (
          <input
            className="ask-single-input"
            placeholder="Node name (e.g. FastAPI)"
            value={nodeA}
            onChange={(e) => setNodeA(e.target.value)}
            required
          />
        ) : (
          <textarea
            ref={textareaRef}
            className="ask-textarea"
            rows={3}
            placeholder="A name, path or words, e.g. graph summary"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            required
          />
        )}

        <button className="ask-submit" type="submit" disabled={loading}>
          {loading ? "Running…" : "Ask"}
        </button>
      </form>

      {/* Loading skeleton in answer area */}
      {loading && (
        <div className="ask-skeleton-area">
          <WorkingStatus label="Searching the lookup index" detail="Collecting answer evidence" />
          <Skeleton height={14} width="80%" style={{ marginBottom: 10 }} />
          <Skeleton height={12} style={{ marginBottom: 8 }} />
          <Skeleton height={12} width="90%" style={{ marginBottom: 8 }} />
          <Skeleton height={12} width="65%" />
        </div>
      )}

      {error && !loading && <div className="ask-error">{error}</div>}

      {response && !loading && (
        <div className="ask-result">
          <div className="ask-answer">
            <pre className="ask-answer-text">{response.answer}</pre>
          </div>

          {response.evidence.length > 0 && (
            <details className="ask-evidence" open>
              <summary className="ask-evidence-summary">
                {response.status === "ambiguous" ? "Candidates" : "Evidence nodes"} ({response.evidence.length})
              </summary>
              <ul className="ask-evidence-list">
                {response.evidence.map((e, i) => (
                  <li key={i} className="ask-evidence-item">
                    <button
                      type="button"
                      className="evidence-node-button"
                      onClick={() => onEvidenceNavigate?.({
                        kind: "node",
                        source: "ask",
                        nodeId: e.handle,
                        label: e.label,
                        anchors: evidenceAnchors(response, i),
                      })}
                      title="Open this evidence node on the Map"
                    >
                      {e.label}
                    </button>
                    <span className="evidence-src">
                      {e.repo}{e.src ? ` · ${e.src}` : ""}{e.loc ? ` ${e.loc}` : ""}
                      {e.kind ? ` · ${e.kind}` : ""}
                    </span>
                    {e.relation && (
                      <span className="evidence-relation">
                        {e.direction === "in" ? `← ${e.relation} (points here)` : `→ ${e.relation}`}
                        {e.depth && e.depth > 1 ? ` · ${e.depth} steps` : ""}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </details>
          )}

          {response.suggestions.length > 0 && (
            <div className="ask-suggestions">
              <span className="ask-suggestions-label">Follow-up:</span>
              <div className="ask-suggestions-row">
                {response.suggestions.map((s, i) => (
                  <button
                    key={i}
                    type="button"
                    className="suggestion-btn"
                    onClick={() => handleSuggestion(s)}
                  >
                    {s.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          <p className="ask-session-id">Session {response.session_id}</p>
        </div>
      )}

      {/* Empty state — shown before any interaction */}
      {!loading && !response && !error && (
        <div className="ask-empty">
          <p className="ask-empty-hint">
            Find where something is, what it calls and what calls it, or how two names connect, across the indexed repositories.
          </p>
          <p className="ask-empty-shortcut">Tip: <kbd>Ctrl+K</kbd> focuses this tab from anywhere.</p>
        </div>
      )}
    </div>
  );
}

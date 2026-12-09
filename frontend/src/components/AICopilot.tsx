import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent as ReactMouseEvent } from "react";
import { createPortal } from "react-dom";
import { apiErrorMessage, apiFetch } from "../api/client";
import type { ActiveCockpitContext } from "../domain/cockpitContext";
import { COPILOT_PROMPT_EVENT, type CopilotPromptEventDetail } from "../domain/copilotEvents";

interface Vec2 { x: number; y: number; }
interface Size { w: number; h: number; }
interface Msg { role: "user" | "assistant"; content: string; nodesUsed?: number; }

export type ConnStatus = "ok" | "degraded" | "offline";

interface AICopilotProps {
  onNavigateSettings?: () => void;
  activeContext?: ActiveCockpitContext | null;
  /** Where the button sits until the owner drags it away: a slot in the map's
   *  title row, or the top bar on screens without one. */
  home: HTMLElement | null;
  connStatus?: ConnStatus;
}

// The owner chose the button's home on 2026-12-09 (design guide row 3). The
// old "copilot_pos" key held a fixed screen spot, which covered content once
// the page scrolled, so it is no longer read.
const LS_FLOAT = "copilot_float_pos";
const LS_SIZE  = "copilot_size";
const LS_EXP   = "copilot_expanded";
const MIN_W    = 280;
const MIN_H    = 320;
const MARGIN   = 16;
const BTN      = 40;
const DRAG_MIN = 4;
const DEF_SIZE: Size = { w: 380, h: 480 };

function lsGet<T>(key: string, fallback: T): T {
  try { const v = localStorage.getItem(key); return v ? (JSON.parse(v) as T) : fallback; }
  catch { return fallback; }
}

function clampedPos(p: Vec2, sz: Size): Vec2 {
  return {
    x: Math.max(MARGIN, Math.min(p.x, window.innerWidth  - sz.w - MARGIN)),
    y: Math.max(MARGIN, Math.min(p.y, window.innerHeight - sz.h - MARGIN)),
  };
}

/** Open the panel just under the button with right edges aligned, or above
 *  the button when there is no room below. */
function panelPosFor(button: DOMRect, sz: Size): Vec2 {
  const below = button.bottom + 8;
  const y = below + sz.h + MARGIN <= window.innerHeight ? below : button.top - sz.h - 8;
  return clampedPos({ x: button.right - sz.w, y }, sz);
}

const BUTTON_HINT: Record<ConnStatus, string> = {
  ok: "Open the AI assistant. Drag to move it.",
  degraded: "AI offline: the local AI service (Ollama) is not running. Drag to move.",
  offline: "Backend offline: the cockpit's backend is not answering. Drag to move.",
};

function contextSummary(context: ActiveCockpitContext | null | undefined): string {
  if (!context) return "";
  if (context.kind === "overlap-finding") {
    return [
      `Active cockpit context: overlap finding ${context.fingerprint} (${context.method}).`,
      `Finding: ${context.detail}`,
      `Locations: ${context.locations.slice(0, 8).join("; ")}`,
      context.action ? `Scanner's suggested action: ${context.action}` : "",
    ].filter(Boolean).join("\n");
  }
  if (context.kind === "node") {
    return [
      "Active cockpit context: map node.",
      `Node: ${context.label ?? context.nodeId}`,
      context.clusterId ? `Cluster: ${context.clusterId}` : "",
      context.nodeType ? `Type: ${context.nodeType}` : "",
    ].filter(Boolean).join("\n");
  }
  if (context.kind === "cluster") {
    return `Active cockpit context: cluster ${context.label ?? context.clusterId}.`;
  }
  if (context.kind === "recommendation") {
    return `Active cockpit context: recommendation ${context.label ?? context.recommendationId}.`;
  }
  return `Active cockpit context: decision ${context.label ?? context.targetId}.`;
}

type DragMode = "none" | "button-pending" | "button" | "panel" | "resize";

export function AICopilot({ onNavigateSettings, activeContext = null, home, connStatus = "ok" }: AICopilotProps) {
  const [expanded, setExpanded] = useState<boolean>(() => lsGet(LS_EXP, false));
  const [size,     setSize]     = useState<Size>(() => lsGet(LS_SIZE, DEF_SIZE));
  // null: the button sits in its home slot. A point: the owner dragged it there.
  const [floatPos, setFloatPos] = useState<Vec2 | null>(() => lsGet<Vec2 | null>(LS_FLOAT, null));
  const [panelPos, setPanelPos] = useState<Vec2 | null>(null);

  const [msgs,      setMsgs]      = useState<Msg[]>([]);
  const [input,     setInput]     = useState("");
  const [streaming, setStreaming] = useState(false);

  const drag        = useRef<DragMode>("none");
  const dragMoved   = useRef(false);
  const dragStart   = useRef<Vec2>({ x: 0, y: 0 });
  const dragOff     = useRef<Vec2>({ x: 0, y: 0 });
  const resizeStart = useRef({ x: 0, y: 0, w: 0, h: 0 });
  const btnRef      = useRef<HTMLButtonElement>(null);
  const bodyRef     = useRef<HTMLDivElement>(null);
  const inputRef    = useRef<HTMLTextAreaElement>(null);
  const floatSnap   = useRef(floatPos);
  const sizeSnap    = useRef(size);

  useEffect(() => { floatSnap.current = floatPos; }, [floatPos]);
  useEffect(() => { sizeSnap.current  = size;     }, [size]);

  // Auto-scroll messages
  useEffect(() => {
    if (bodyRef.current) bodyRef.current.scrollTop = bodyRef.current.scrollHeight;
  }, [msgs]);

  // A panel left open from the last visit opens beside the button once the
  // button has a place on the page.
  useLayoutEffect(() => {
    if (expanded && !panelPos && btnRef.current) {
      setPanelPos(panelPosFor(btnRef.current.getBoundingClientRect(), sizeSnap.current));
    }
  }, [expanded, panelPos, home, floatPos]);

  // Global drag / resize mouse handlers
  useEffect(() => {
    function onMove(e: MouseEvent) {
      const mode = drag.current;
      if (mode === "button-pending") {
        const moved = Math.abs(e.clientX - dragStart.current.x) + Math.abs(e.clientY - dragStart.current.y);
        if (moved < DRAG_MIN) return;
        drag.current = "button";
        dragMoved.current = true;
      }
      if (drag.current === "button") {
        setFloatPos({ x: e.clientX - dragOff.current.x, y: e.clientY - dragOff.current.y });
      } else if (mode === "panel") {
        setPanelPos({ x: e.clientX - dragOff.current.x, y: e.clientY - dragOff.current.y });
      } else if (mode === "resize") {
        const s = resizeStart.current;
        setSize({ w: Math.max(MIN_W, s.w + e.clientX - s.x), h: Math.max(MIN_H, s.h + e.clientY - s.y) });
      }
    }
    function onUp() {
      const mode = drag.current;
      drag.current = "none";
      if (mode === "button" && floatSnap.current) {
        localStorage.setItem(LS_FLOAT, JSON.stringify(clampedPos(floatSnap.current, { w: BTN, h: BTN })));
      }
      if (mode === "resize") localStorage.setItem(LS_SIZE, JSON.stringify(sizeSnap.current));
    }
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup",   onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup",   onUp);
    };
  }, []);

  function openPanel() {
    if (btnRef.current) setPanelPos(panelPosFor(btnRef.current.getBoundingClientRect(), sizeSnap.current));
    setExpanded(true);
    localStorage.setItem(LS_EXP, JSON.stringify(true));
    setTimeout(() => inputRef.current?.focus(), 30);
  }

  function closePanel() {
    setExpanded(false);
    localStorage.setItem(LS_EXP, JSON.stringify(false));
  }

  function toggle() {
    if (expanded) closePanel();
    else openPanel();
  }

  function sendHome() {
    setFloatPos(null);
    localStorage.removeItem(LS_FLOAT);
    setPanelPos(null);
  }

  async function sendText(rawText: string, contextOverride: ActiveCockpitContext | null = activeContext) {
    const text = rawText.trim();
    if (!text || streaming) return;
    setInput("");
    const history = msgs.slice(-20).map(m => ({ role: m.role, content: m.content }));
    setMsgs(prev => [...prev, { role: "user", content: text }, { role: "assistant", content: "" }]);
    setStreaming(true);
    const activeContextSummary = contextSummary(contextOverride);
    const message = activeContextSummary
      ? `${text}\n\n${activeContextSummary}`
      : text;

    try {
      const r = await apiFetch(`/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message, history, include_graph_context: true }),
      });
      if (!r.ok || !r.body) throw new Error(await apiErrorMessage(r));

      const reader = r.body.getReader();
      const dec    = new TextDecoder();
      let buf      = "";
      let nodesUsed: number | undefined;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop() ?? "";
        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          try {
            const pl = JSON.parse(line.slice(6)) as { type: string; token?: string; nodes_used?: number; message?: string };
            if (pl.type === "meta") {
              nodesUsed = pl.nodes_used;
            } else if (pl.type === "token") {
              setMsgs(prev => {
                const next = [...prev];
                const last = next[next.length - 1];
                if (last?.role === "assistant") next[next.length - 1] = { ...last, content: last.content + (pl.token ?? "") };
                return next;
              });
            } else if (pl.type === "error") {
              setMsgs(prev => {
                const next = [...prev];
                const last = next[next.length - 1];
                if (last?.role === "assistant") next[next.length - 1] = { ...last, content: `Error: ${pl.message ?? "Ollama unreachable"}` };
                return next;
              });
            }
          } catch { /* skip malformed */ }
        }
      }
      setMsgs(prev => {
        const next = [...prev];
        const last = next[next.length - 1];
        if (last?.role === "assistant") next[next.length - 1] = { ...last, nodesUsed };
        return next;
      });
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Connection error — is Ollama running?";
      setMsgs(prev => {
        const next = [...prev];
        const last = next[next.length - 1];
        if (last?.role === "assistant") next[next.length - 1] = { ...last, content: message };
        return next;
      });
    } finally {
      setStreaming(false);
    }
  }

  function send() {
    void sendText(input);
  }

  useEffect(() => {
    function onPrompt(event: Event) {
      const detail = (event as CustomEvent<CopilotPromptEventDetail>).detail;
      const prompt = detail?.prompt?.trim() ?? "";
      if (!prompt) return;
      const context = detail.context === undefined ? activeContext : detail.context;
      if (!expanded) openPanel();
      if (detail.autoSend === false || streaming) {
        setInput(prompt);
        setTimeout(() => inputRef.current?.focus(), 30);
        return;
      }
      void sendText(prompt, context ?? null);
    }

    window.addEventListener(COPILOT_PROMPT_EVENT, onPrompt);
    return () => window.removeEventListener(COPILOT_PROMPT_EVENT, onPrompt);
  }, [activeContext, expanded, msgs, streaming]);

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); }
    if (e.key === "Escape") { e.preventDefault(); closePanel(); btnRef.current?.focus(); }
  }

  function startButtonDrag(e: ReactMouseEvent<HTMLButtonElement>) {
    if (e.button !== 0) return;
    const rect = e.currentTarget.getBoundingClientRect();
    drag.current      = "button-pending";
    dragMoved.current = false;
    dragStart.current = { x: e.clientX, y: e.clientY };
    dragOff.current   = { x: e.clientX - rect.left, y: e.clientY - rect.top };
  }

  // ── The button: in its home slot, or where the owner dropped it ─────────
  const shownFloat = floatPos ? clampedPos(floatPos, { w: BTN, h: BTN }) : null;
  const button = (
    <button
      ref={btnRef}
      className={`copilot-toggle-btn${shownFloat ? " floating" : ""}${connStatus === "ok" ? "" : " copilot-ai-off"}`}
      style={shownFloat ? { left: shownFloat.x, top: shownFloat.y } : undefined}
      onMouseDown={startButtonDrag}
      onClick={() => { if (!dragMoved.current) toggle(); dragMoved.current = false; }}
      title={BUTTON_HINT[connStatus]}
      type="button"
      aria-label={expanded ? "Close the AI assistant" : "Open the AI assistant"}
      aria-expanded={expanded}
    >
      <span className="copilot-toggle-label">AI</span>
    </button>
  );
  const buttonHost = shownFloat ? document.body : home;
  const placedButton = buttonHost ? createPortal(button, buttonHost) : null;

  if (!expanded) return placedButton;

  // ── Expanded panel ───────────────────────────────────────────────────────
  const shownPanel = clampedPos(panelPos ?? { x: window.innerWidth, y: window.innerHeight }, size);
  return (
    <>
      {placedButton}
      <div
        className="copilot-panel"
        style={{ left: shownPanel.x, top: shownPanel.y, width: size.w, height: size.h }}
        role="dialog"
        aria-label="AI assistant"
      >
        {/* Header — drag handle */}
        <div
          className="copilot-header"
          onMouseDown={(e) => {
            if ((e.target as HTMLElement).closest("button")) return;
            e.preventDefault();
            drag.current    = "panel";
            dragOff.current = { x: e.clientX - shownPanel.x, y: e.clientY - shownPanel.y };
          }}
        >
          <span className="copilot-title">AI assistant</span>
          <div className="copilot-header-btns">
            {floatPos && (
              <button type="button" className="copilot-hdr-btn" onClick={sendHome} title="Put the AI button back in its home spot" aria-label="Put the AI button back in its home spot">⌂</button>
            )}
            <button type="button" className="copilot-hdr-btn" onClick={() => setMsgs([])} title="New conversation" aria-label="New conversation">＋</button>
            {onNavigateSettings && (
              <button type="button" className="copilot-hdr-btn" onClick={onNavigateSettings} title="AI settings" aria-label="AI settings">⚙</button>
            )}
            <button type="button" className="copilot-hdr-btn" onClick={closePanel} title="Close" aria-label="Close the AI assistant">−</button>
          </div>
        </div>

        {/* Message list */}
        <div className="copilot-body" ref={bodyRef}>
          {msgs.length === 0 ? (
            <div className="copilot-empty">
              {connStatus === "degraded"
                ? "The local AI service (Ollama) is not running, so the assistant cannot answer yet. Start the Ollama app, or run \"ollama serve\" in a terminal, then ask again. AI settings shows the connection."
                : connStatus === "offline"
                  ? "The cockpit's backend is not answering. Start it again with launcher/launch-cockpit.ps1 -Restart."
                  : "Ask anything about your knowledge graph. Active map context is included automatically."}
            </div>
          ) : (
            msgs.map((m, i) => (
              <div key={i} className={`copilot-msg copilot-msg-${m.role}`}>
                <div className="copilot-msg-text">
                  {m.content}
                  {m.role === "assistant" && streaming && i === msgs.length - 1 && (
                    <span className="copilot-cursor-blink" />
                  )}
                </div>
                {m.role === "assistant" && m.nodesUsed !== undefined && m.nodesUsed > 0 && (
                  <div className="copilot-nodes-chip">{m.nodesUsed} nodes used</div>
                )}
              </div>
            ))
          )}
        </div>

        {/* Input area */}
        <div className="copilot-footer">
          <textarea
            ref={inputRef}
            className="copilot-input"
            placeholder="Ask… (Enter to send, Shift+Enter for newline)"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKeyDown}
            disabled={streaming}
            rows={2}
          />
          <button
            type="button"
            className={`copilot-send-btn${streaming ? " sending" : ""}`}
            onClick={send}
            disabled={streaming || !input.trim()}
            aria-label="Send"
          >
            {streaming ? "…" : "↵"}
          </button>
        </div>

        {/* Resize handle — bottom-right corner */}
        <div
          className="copilot-resize"
          onMouseDown={(e) => {
            e.preventDefault();
            e.stopPropagation();
            drag.current        = "resize";
            resizeStart.current = { x: e.clientX, y: e.clientY, w: sizeSnap.current.w, h: sizeSnap.current.h };
          }}
          title="Drag to resize"
        />
      </div>
    </>
  );
}

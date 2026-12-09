import { useEffect, useState } from "react";
import { askSuggestion, loadSuggestion, type Risk, type Suggestion, type SuggestionOption, type SuggestionRef } from "../domain/suggestions";
import "./suggestions.css";

// Suggestions with cost and benefit (plan slice M7), under a clean-up or overlap item. The options come from
// the rules at once; "Get options for this item" asks the owner's own agent login and the answer is kept.

const RISK_TONE: Record<Risk, string> = { low: "good", medium: "warn", high: "danger" };

function when(stamp: string): string {
  const at = new Date(stamp);
  return Number.isNaN(at.getTime()) ? stamp : at.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

/** `onChoose` saves a choice from the panel; leave it out where the row has its own choice buttons. */
export function Suggestions({ itemRef, choice, onChoose }: {
  itemRef: SuggestionRef; choice?: string | null; onChoose?: (id: string | null) => Promise<void> | void;
}) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<Suggestion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const refText = JSON.stringify(itemRef);

  useEffect(() => {
    if (!open || data) return;
    const control = new AbortController();
    loadSuggestion(itemRef, control.signal).then(setData).catch((e) => { if (!control.signal.aborted) setError(message(e)); });
    return () => control.abort();
  }, [open, refText]); // eslint-disable-line react-hooks/exhaustive-deps

  async function ask() {
    setAsking(true);
    setError(null);
    try {
      setData(await askSuggestion(itemRef, Boolean(data?.kept?.current)));
    } catch (e) {
      setError(message(e));
    } finally {
      setAsking(false);
    }
  }

  const kept = data?.kept ?? null;
  const options = kept?.options ?? data?.options ?? [];
  const chosen = choice !== undefined ? choice : data?.choice ?? null;
  return (
    <div className="sg">
      <button type="button" className="sg-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "Hide options" : "Options, cost and benefit"}
      </button>
      {open && (
        <div className="sg-panel">
          {!data && !error && <p className="sg-note" role="status">Loading the options…</p>}
          {data && (
            <>
              <p className="sg-note">
                {kept
                  ? <>Weighed for this item by {kept.agent}{kept.model ? ` (${kept.model})` : ""}, {when(kept.at)}.
                    {!kept.current && <strong> The item has changed since; ask again for an up-to-date answer.</strong>}</>
                  : <>General options for this kind of item. Ask for options weighed against this item's own files and history.</>}
              </p>
              {kept?.recommended && (
                <p className="sg-why"><strong>Recommended: {options.find((o) => o.id === kept.recommended)?.label}.</strong> {kept.why}</p>
              )}
              <ul className="sg-options">
                {options.map((o) => (
                  <OptionRow key={o.id} option={o} recommended={kept?.recommended === o.id} chosen={chosen === o.id}
                    onChoose={onChoose ? () => onChoose(chosen === o.id ? null : o.id) : undefined} />
                ))}
              </ul>
              {kept && kept.steps.length > 0 && (
                <div className="sg-list"><strong>Steps, if you go ahead</strong><ol>{kept.steps.map((s) => <li key={s}>{s}</li>)}</ol></div>
              )}
              {kept && kept.check_first.length > 0 && (
                <div className="sg-list"><strong>Check first</strong><ul>{kept.check_first.map((s) => <li key={s}>{s}</li>)}</ul></div>
              )}
              <div className="sg-ask">
                <button type="button" className={kept ? "gf-btn" : "gf-btn gf-btn-primary"} onClick={ask} disabled={asking}>
                  {asking ? "Asking…" : kept ? "Ask again" : "Get options for this item"}
                </button>
                <span className="sg-note">
                  {asking ? "Waiting for the answer, usually 15 to 40 seconds."
                    : "Runs on your own Claude Code (or Codex) login on this computer, never an API key. The answer is kept, so it is not asked twice while the item stays the same."}
                </span>
              </div>
              <p className="sg-note">The cockpit only advises: acting on a choice stays with you.</p>
            </>
          )}
          {error && <p className="gf-message" data-tone="danger">{error}</p>}
        </div>
      )}
    </div>
  );
}

function OptionRow({ option, recommended, chosen, onChoose }: {
  option: SuggestionOption; recommended: boolean; chosen: boolean; onChoose?: () => void;
}) {
  return (
    <li className="sg-option" data-chosen={chosen || undefined}>
      <div className="sg-option-head">
        <strong>{option.label}</strong>
        {recommended && <span className="gf-chip" data-tone="info">recommended</span>}
        <span className="gf-chip" data-tone={RISK_TONE[option.risk]}>{option.risk} risk</span>
        {chosen && <span className="gf-chip" data-tone="good">your choice</span>}
        {onChoose && (
          <button type="button" className="gf-btn sg-choose" aria-pressed={chosen} onClick={onChoose}>
            {chosen ? "Undo choice" : "Choose"}
          </button>
        )}
      </div>
      <dl>
        <dt>Cost</dt><dd>{option.cost}</dd>
        <dt>Benefit</dt><dd>{option.benefit}</dd>
      </dl>
    </li>
  );
}

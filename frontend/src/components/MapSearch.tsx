import { useEffect, useRef, useState } from "react";
import { searchGraph, type SearchResult } from "../domain/evidence";

// Find a file or symbol in the workspace graph and open its neighbourhood in Evidence.

interface Props {
  onPick: (result: SearchResult) => void;
}

export function MapSearch({ onPick }: Props) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const text = query.trim();
    if (text.length < 2) {
      setResults(null);
      setError(null);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      searchGraph(text, controller.signal)
        .then((found) => { setResults(found); setError(null); })
        .catch((e) => {
          if (controller.signal.aborted) return;
          setResults(null);
          setError(e instanceof Error ? e.message : String(e));
        });
    }, 250);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [query]);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!boxRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  function pick(result: SearchResult) {
    setOpen(false);
    setQuery(result.label);
    onPick(result);
  }

  return (
    <div className="map-search" ref={boxRef}>
      <input
        type="search"
        className="map-search-input"
        placeholder="Find a file or symbol"
        aria-label="Find a file or symbol on the map"
        value={query}
        onChange={(e) => { setQuery(e.target.value); setOpen(true); }}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (e.key === "Escape") setOpen(false);
          if (e.key === "Enter" && results?.length) pick(results[0]);
        }}
      />
      {open && (error || results) && (
        <div className="map-search-results" role="listbox" aria-label="Search results">
          {error ? (
            <div className="map-search-empty" role="alert">{error}</div>
          ) : results && results.length === 0 ? (
            <div className="map-search-empty">No matching files or symbols.</div>
          ) : results?.map((result) => (
            <button
              key={result.id}
              type="button"
              role="option"
              aria-selected={false}
              className="map-search-row"
              onClick={() => pick(result)}
              title={`${result.repo} / ${result.relative_path}`}
            >
              <span className="map-search-label">{result.label}</span>
              <span className="map-search-path">
                {result.repo} · {result.relative_path}
                {result.signal_tier === "evidence" || result.signal_tier === "hidden" ? " · low signal" : ""}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

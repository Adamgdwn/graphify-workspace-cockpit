// The 3D map's "about" panels (plan: "The map as a working tool", slice M3).
// The server answers what a point, a link or one item is and what connects it
// (/map/about); these only lay that answer out and pass clicks back.

import type { ReactNode } from "react";

export type ItemRef = {
  id: string;
  label: string;
  kind: string;
  repo: string;
  path: string;
  line: number | null;
  hidden: boolean;
};

type RelationCount = { relation: string; words: string; count: number };
type PointCount = { id: string; label: string; count: number; relations: RelationCount[] };
type Listed = ItemRef & { relation: string; words: string; at_line: number | null };
type Copy = {
  fingerprint: string;
  method: string;
  score: number;
  detail: string;
  locations: { repo: string; path: string; handle: string }[];
};
type LinkSide = {
  source: string;
  target: string;
  count: number;
  relations: RelationCount[];
  examples: { from: ItemRef; to: ItemRef; words: string; line: number | null }[];
};

export type AboutPoint = {
  kind: "point";
  point: { id: string; label: string };
  uses: PointCount[];
  used_by: PointCount[];
  uses_total: number;
  used_by_total: number;
  most_used: (ItemRef & { count: number; from: string[] })[];
  overlaps?: { count: number; inside: number; partners: { repo: string; count: number; methods: Record<string, number> }[] };
};

export type AboutLink = {
  kind: "link";
  a: { id: string; label: string };
  b: { id: string; label: string };
  count: number;
  a_to_b: LinkSide;
  b_to_a: LinkSide;
};

export type AboutItem = {
  kind: "item";
  item: ItemRef;
  uses: Listed[];
  uses_total: number;
  used_by: Listed[];
  used_by_total: number;
  used_by_relations: RelationCount[];
  held_by: Listed[];
  holds: Listed[];
  holds_total: number;
  purpose: string | null;
  excerpt: { start_line: number | null; lines: string[]; unavailable_reason: string } | null;
  last_change: string | null;
  copies: Copy[];
};

export type About = AboutPoint | AboutLink | AboutItem;

export type AboutActions = {
  onItem: (item: ItemRef) => void;
  onPoint: (id: string) => void;
  onLink: (source: string, target: string) => void;
};

// Overlap methods as the owner would say them: [one, many].
const METHOD_WORDS: Record<string, [string, string]> = {
  folder_copy: ["copy of the whole folder", "copies of the whole folder"],
  exact_file: ["identical file", "identical files"],
  exact_section: ["identical section", "identical sections"],
  token_clone: ["copied code", "copied code"],
  near_duplicate: ["near-duplicate", "near-duplicates"],
  semantic: ["same meaning", "same meaning"],
};

export function methodWords(method: string, n = 1): string {
  const words = METHOD_WORDS[method];
  if (!words) return method.replace(/_/g, " ");
  return n === 1 ? words[0] : words[1];
}

function count(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString()} ${n === 1 ? one : many}`;
}

function relations(list: RelationCount[]): string {
  return list.map((r) => `${r.count.toLocaleString()} ${r.words}`).join(", ");
}

function Place({ item, line }: { item: ItemRef; line?: number | null }) {
  const at = line === undefined ? item.line : line;
  return (
    <span className="gf-mono map3d-place" title={`${item.repo}: ${item.path}`}>
      {item.path}{at ? `:${at}` : ""}
    </span>
  );
}

function ItemButton({ item, actions }: { item: ItemRef; actions: AboutActions }) {
  return (
    <button type="button" className="map3d-item" onClick={() => actions.onItem(item)}>
      {item.label}
    </button>
  );
}

function Shown({ total, shown }: { total: number; shown: number }) {
  return total > shown ? <p className="gf-help">Showing {shown.toLocaleString()} of {total.toLocaleString()}.</p> : null;
}

export function PointAbout({ about, level, actions }: { about: AboutPoint; level: string; actions: AboutActions }) {
  const me = about.point.id;
  return (
    <>
      {about.uses_total + about.used_by_total === 0 ? (
        <p className="gf-help">No code or document here links to the other {level}s on this map.</p>
      ) : null}
      {about.uses.length > 0 && (
        <>
          <h3>Uses</h3>
          <ul className="map3d-list">
            {about.uses.map((p) => (
              <li key={p.id}>
                <button type="button" onClick={() => actions.onLink(me, p.id)} title={relations(p.relations)}>{p.label}</button>
                <span>{count(p.count, "link")}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {about.used_by.length > 0 && (
        <>
          <h3>Used by</h3>
          <ul className="map3d-list">
            {about.used_by.map((p) => (
              <li key={p.id}>
                <button type="button" onClick={() => actions.onLink(p.id, me)} title={relations(p.relations)}>{p.label}</button>
                <span>{count(p.count, "link")}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {about.most_used.length > 0 && (
        <>
          <h3>Most used from other {level}s</h3>
          <ul className="map3d-rows">
            {about.most_used.map((item) => (
              <li key={item.id}>
                <ItemButton item={item} actions={actions} />
                <Place item={item} />
                <span className="map3d-note">{count(item.count, "link")} from {item.from.join(", ")}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {about.overlaps && about.overlaps.count > 0 && (
        <>
          <h3>Overlaps</h3>
          <p className="map3d-text">
            {count(about.overlaps.count, "overlap")} found{about.overlaps.inside ? `, ${about.overlaps.inside.toLocaleString()} of them inside this folder` : ""}.
          </p>
          <ul className="map3d-rows">
            {about.overlaps.partners.slice(0, 6).map((partner) => (
              <li key={partner.repo}>
                <a href={`#overlaps/${encodeURIComponent(about.point.label)}/${encodeURIComponent(partner.repo)}`}>
                  With {partner.repo}: {partner.count.toLocaleString()} →
                </a>
                <span className="map3d-note">
                  {Object.entries(partner.methods).map(([method, n]) => `${n.toLocaleString()} ${methodWords(method, n)}`).join(", ")}
                </span>
              </li>
            ))}
          </ul>
          <p className="gf-help">Choose a pair to see where they line up and what only one has.</p>
        </>
      )}
    </>
  );
}

function LinkDirection({ side, names, actions }: { side: LinkSide; names: Record<string, string>; actions: AboutActions }) {
  const source = names[side.source];
  const target = names[side.target];
  if (!side.count) return <p className="gf-help">Nothing in {source} uses {target}.</p>;
  return (
    <>
      <h3>{source} uses {target}: {side.count.toLocaleString()}</h3>
      <p className="map3d-note">{relations(side.relations)}</p>
      <ul className="map3d-rows">
        {side.examples.map((example, index) => (
          <li key={`${example.from.id}-${example.to.id}-${index}`}>
            <span className="map3d-sentence">
              <ItemButton item={example.from} actions={actions} /> {example.words} <ItemButton item={example.to} actions={actions} />
            </span>
            <Place item={example.from} line={example.line} />
          </li>
        ))}
      </ul>
      <Shown total={side.count} shown={side.examples.length} />
    </>
  );
}

export function LinkAbout({ about, actions }: { about: AboutLink; actions: AboutActions }) {
  const names = { [about.a.id]: about.a.label, [about.b.id]: about.b.label };
  // The busier direction first.
  const sides = about.b_to_a.count > about.a_to_b.count ? [about.b_to_a, about.a_to_b] : [about.a_to_b, about.b_to_a];
  return (
    <>
      <p className="map3d-text">
        {count(about.count, "link")} between <button type="button" className="map3d-item" onClick={() => actions.onPoint(about.a.id)}>{about.a.label}</button> and{" "}
        <button type="button" className="map3d-item" onClick={() => actions.onPoint(about.b.id)}>{about.b.label}</button>.
      </p>
      {sides.map((side) => <LinkDirection key={`${side.source}->${side.target}`} side={side} names={names} actions={actions} />)}
    </>
  );
}

function ItemList({ title, items, total, actions, usedBy = false }: {
  title: ReactNode;
  items: Listed[];
  total: number;
  actions: AboutActions;
  usedBy?: boolean;
}) {
  if (!items.length) return null;
  return (
    <>
      <h3>{title}</h3>
      <ul className="map3d-rows">
        {items.map((item, index) => (
          <li key={`${item.id}-${item.relation}-${index}`}>
            {usedBy
              ? <span className="map3d-sentence"><ItemButton item={item} actions={actions} /> {item.words} it</span>
              : <span className="map3d-sentence">{item.words} <ItemButton item={item} actions={actions} /></span>}
            <Place item={item} line={usedBy ? item.at_line : item.line} />
          </li>
        ))}
      </ul>
      <Shown total={total} shown={items.length} />
    </>
  );
}

function shortDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function ItemAbout({ about, actions }: { about: AboutItem; actions: AboutActions }) {
  const { item } = about;
  const excerpt = about.excerpt;
  return (
    <>
      <p className="map3d-sub">
        {item.kind === "document" ? "Document" : item.kind === "rationale" ? "Note" : "Code"} in {item.repo}
        {item.hidden ? " · a hidden item" : ""}
      </p>
      <p className="map3d-text">
        <Place item={item} />
        {about.last_change ? <span className="map3d-note"> · file changed {shortDate(about.last_change)}</span> : null}
      </p>
      {excerpt && excerpt.lines.length > 0 ? (
        <pre className="map3d-excerpt" aria-label="Source near this item">
          {excerpt.lines.map((line, index) => `${String((excerpt.start_line ?? 1) + index).padStart(4)}  ${line}`).join("\n")}
        </pre>
      ) : excerpt?.unavailable_reason ? <p className="gf-help">{excerpt.unavailable_reason}</p> : null}
      <ItemList title="Inside" items={about.held_by} total={about.held_by.length} actions={actions} />
      <ItemList title={`Uses: ${about.uses_total.toLocaleString()}`} items={about.uses} total={about.uses_total} actions={actions} />
      <ItemList
        title={<>Used by: {about.used_by_total.toLocaleString()} <span className="map3d-note">({relations(about.used_by_relations)})</span></>}
        items={about.used_by}
        total={about.used_by_total}
        actions={actions}
        usedBy
      />
      {about.uses_total + about.used_by_total === 0 ? <p className="gf-help">Nothing on the map uses it, and it uses nothing.</p> : null}
      <ItemList title={`Holds: ${about.holds_total.toLocaleString()}`} items={about.holds} total={about.holds_total} actions={actions} />
      {about.copies.length > 0 && (
        <>
          <h3>Copies: {about.copies.length.toLocaleString()}</h3>
          <ul className="map3d-rows">
            {about.copies.slice(0, 8).map((copy) => {
              const others = copy.locations.filter((loc) => !(loc.repo === item.repo && loc.path === item.path));
              return (
                <li key={copy.fingerprint}>
                  <strong>{methodWords(copy.method)[0].toUpperCase() + methodWords(copy.method).slice(1)}</strong>
                  {others.slice(0, 3).map((loc) => <span key={loc.handle} className="gf-mono map3d-place" title={loc.handle}>{loc.repo}: {loc.path}</span>)}
                  {others.length > 3 ? <span className="map3d-note">and {others.length - 3} more</span> : null}
                </li>
              );
            })}
          </ul>
        </>
      )}
    </>
  );
}

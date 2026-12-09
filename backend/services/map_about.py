"""What one thing on the map is and what connects it (plan: "The map as a working tool", slice M3).

The map's points are groups of graph items: folders at the top level, the
parts of one folder inside it. A link between two points stands for the
item-level links between them. This module answers, from the graph alone:

- ``about_link``: the item-level links behind one map link, each way, with
  the file and line where each happens;
- ``about_point``: which other points a point uses and is used by, and the
  items in it that others use most;
- ``about_item``: what one item uses, what uses it and what holds it.

The route adds what needs files or the index (source excerpt, last change,
copies) and the grouping rules, which belong to the map summary.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from .evidence_graph import Edge, EvidenceGraph

# How a link reads, from its source: "<source> calls <target>".
RELATION_WORDS = {
    "calls": "calls",
    "indirect_call": "calls (indirectly)",
    "imports": "imports",
    "imports_from": "imports from",
    "dynamic_import": "imports (at run time)",
    "re_exports": "re-exports",
    "references": "refers to",
    "reads_from": "reads",
    "writes_to": "writes",
    "method": "has the method",
    "contains": "contains",
    "defines": "defines",
    "declares": "declares",
    "indexes": "indexes",
    "triggers": "triggers",
    "executes": "runs",
    "inherits": "inherits from",
    "implements": "implements",
    "uses": "uses",
    "rationale_for": "explains",
}
# Mentions from documents and notes: listed after code that depends on the item.
MENTIONS = frozenset({"references", "rationale_for"})
# Holding, not using: kept apart so "uses" means a real dependency.
HOLDING = frozenset({"contains", "method", "defines", "declares"})
EXAMPLES = 12
TOP = 10


def relation_words(relation: str) -> str:
    return RELATION_WORDS.get(relation, relation.replace("_", " ") or "links to")


@dataclass(frozen=True)
class Level:
    """One level of the map: which point holds an item, the points' names, and which items are shown."""

    group_of: Callable[[Mapping], str | None]
    labels: Mapping[str, str]
    visible: Callable[[Mapping], bool]


ItemOf = Callable[[Mapping], dict]


def _grouped(index: EvidenceGraph, level: Level) -> Callable[[str], str | None]:
    """A cached ``node id -> point id`` for shown items that belong to a point on this level."""
    cache: dict[str, str | None] = {}

    def group(node_id: str) -> str | None:
        if node_id not in cache:
            node = index.nodes[node_id]
            point = level.group_of(node) if level.visible(node) else None
            cache[node_id] = point if point in level.labels else None
        return cache[node_id]

    return group


def _cross_edges(index: EvidenceGraph, level: Level) -> Iterable[tuple[Edge, str, str]]:
    """Every link between two different points on this level, as the map summary counts them."""
    group = _grouped(index, level)
    for edge in index.edges:
        source, target = group(edge.source), group(edge.target)
        if source and target and source != target:
            yield edge, source, target


def _example(index: EvidenceGraph, edge: Edge, item_of: ItemOf) -> dict:
    return {
        "from": item_of(index.nodes[edge.source]),
        "to": item_of(index.nodes[edge.target]),
        "relation": edge.relation,
        "words": relation_words(edge.relation),
        "line": edge.line,
    }


def _relation_counts(counter: Counter[str]) -> list[dict]:
    return [{"relation": r, "words": relation_words(r), "count": n} for r, n in counter.most_common()]


def about_link(index: EvidenceGraph, level: Level, a: str, b: str, item_of: ItemOf, examples: int = EXAMPLES) -> dict:
    """The item-level links behind the map link between points ``a`` and ``b``, each way."""
    sides = {(a, b): ([], Counter()), (b, a): ([], Counter())}
    for edge, source, target in _cross_edges(index, level):
        side = sides.get((source, target))
        if side is not None:
            side[0].append(edge)
            side[1][edge.relation] += 1

    def direction(source: str, target: str) -> dict:
        edges, relations = sides[(source, target)]
        # Real dependencies first, then the strongest, then in file order.
        ranked = sorted(edges, key=lambda e: (
            e.relation in HOLDING, e.relation in MENTIONS, -e.weight,
            str(index.nodes[e.source].get("source_file") or ""), e.line or 0,
        ))
        return {
            "source": source,
            "target": target,
            "count": len(edges),
            "relations": _relation_counts(relations),
            "examples": [_example(index, e, item_of) for e in ranked[:examples]],
        }

    forward, backward = direction(a, b), direction(b, a)
    return {
        "a": {"id": a, "label": level.labels.get(a, a)},
        "b": {"id": b, "label": level.labels.get(b, b)},
        "count": forward["count"] + backward["count"],
        "a_to_b": forward,
        "b_to_a": backward,
    }


def about_point(index: EvidenceGraph, level: Level, point: str, item_of: ItemOf, top: int = TOP) -> dict:
    """Which points this point uses and is used by, and its items that other points use most."""
    uses: Counter[str] = Counter()
    used_by: Counter[str] = Counter()
    relations: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    wanted: Counter[str] = Counter()  # items in this point, by links from other points
    wanted_from: dict[str, set[str]] = defaultdict(set)
    reaching: Counter[str] = Counter()  # items in this point, by links out to other points
    for edge, source, target in _cross_edges(index, level):
        if source == point:
            uses[target] += 1
            relations[("uses", target)][edge.relation] += 1
            reaching[edge.source] += 1
        elif target == point:
            used_by[source] += 1
            relations[("used_by", source)][edge.relation] += 1
            wanted[edge.target] += 1
            wanted_from[edge.target].add(source)

    def points(counter: Counter[str], way: str) -> list[dict]:
        return [
            {"id": other, "label": level.labels.get(other, other), "count": n, "relations": _relation_counts(relations[(way, other)])}
            for other, n in counter.most_common(top)
        ]

    def items(counter: Counter[str], others: Mapping[str, set[str]] | None = None) -> list[dict]:
        listed = []
        for node_id, n in counter.most_common(top):
            entry = {**item_of(index.nodes[node_id]), "count": n}
            if others is not None:
                entry["from"] = sorted(level.labels.get(o, o) for o in others[node_id])
            listed.append(entry)
        return listed

    return {
        "point": {"id": point, "label": level.labels.get(point, point)},
        "uses": points(uses, "uses"),
        "used_by": points(used_by, "used_by"),
        "uses_total": sum(uses.values()),
        "used_by_total": sum(used_by.values()),
        "most_used": items(wanted, wanted_from),
        "reaching_out": items(reaching),
    }


def about_item(index: EvidenceGraph, node_id: str, item_of: ItemOf, top: int = EXAMPLES) -> dict:
    """What one item uses, what uses it, what holds it and what it holds.

    Each listed item keeps its own ``line``; ``at_line`` is where the link
    happens, in the file of the item it starts from.

    Raises KeyError for an item not in the graph.
    """
    node = index.nodes[node_id]
    uses: list[Edge] = []
    used_by: list[Edge] = []
    held_by: list[Edge] = []
    holds: list[Edge] = []
    for edge in index.edges_of(node_id):
        outgoing = edge.source == node_id
        if edge.relation in HOLDING:
            (holds if outgoing else held_by).append(edge)
        else:
            (uses if outgoing else used_by).append(edge)

    def listed(edges: list[Edge], far_end: Callable[[Edge], str]) -> list[dict]:
        ranked = sorted(edges, key=lambda e: (
            e.relation in MENTIONS, -e.weight, str(index.nodes[far_end(e)].get("label") or ""),
        ))
        return [
            {**item_of(index.nodes[far_end(e)]), "relation": e.relation, "words": relation_words(e.relation), "at_line": e.line}
            for e in ranked[:top]
        ]

    def counts(edges: list[Edge]) -> list[dict]:
        return _relation_counts(Counter(e.relation for e in edges))

    return {
        "item": item_of(node),
        "uses": listed(uses, lambda e: e.target),
        "uses_total": len(uses),
        "uses_relations": counts(uses),
        "used_by": listed(used_by, lambda e: e.source),
        "used_by_total": len(used_by),
        "used_by_relations": counts(used_by),
        "held_by": listed(held_by, lambda e: e.source),
        "holds": listed(holds, lambda e: e.target),
        "holds_total": len(holds),
    }

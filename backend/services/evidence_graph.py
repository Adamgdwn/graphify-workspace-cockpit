"""Scoped reads of the cockpit's workspace graph for the Map's Evidence view.

The Map used to download every node, with excerpts, through `/graph/full`, and
stopped at 15,000 nodes. Evidence now asks for one scope at a time: the whole
graph when it is small, one Overview group, or one node's neighbourhood, plus a
search over labels and paths. This module holds the graph-shaped part: lookup
by ID, adjacency, search ranking and neighbourhood walks. The route shapes the
payloads, because it knows the cockpit's node conventions.
"""

from __future__ import annotations

from collections import defaultdict
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

NodeTest = Callable[[Mapping], bool]


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    relation: str
    weight: float
    line: int | None = None  # where the link happens, in the source item's file


def _line(location: object) -> int | None:
    match = re.search(r"L(\d+)", str(location or ""))
    return int(match.group(1)) if match else None


@dataclass(frozen=True)
class Match:
    node: Mapping
    score: int
    exact: bool


def _text(node: Mapping, key: str) -> str:
    return str(node.get(key) or "").replace("\\", "/").lower()


def _match_score(node: Mapping, phrase: str, terms: list[str]) -> int:
    """How well a node matches: whole label or ID, label prefix, label, path, then all words."""
    label, node_id, path = _text(node, "label"), _text(node, "id"), _text(node, "source_file")
    if phrase in (label, node_id):
        return 100
    if label.startswith(phrase):
        return 70
    if phrase in label:
        return 50
    if phrase in path:
        return 30
    haystack = f"{label} {path}"
    return 10 if all(term in haystack for term in terms) else 0


class EvidenceGraph:
    """Nodes by ID and links by node, built once per loaded graph."""

    def __init__(self, nodes: Iterable[Mapping], links: Iterable[Mapping]) -> None:
        self.nodes: dict[str, Mapping] = {}
        for node in nodes:
            node_id = str(node.get("id") or "")
            if node_id:
                self.nodes.setdefault(node_id, node)
        self.edges: list[Edge] = []
        self._incident: dict[str, list[int]] = defaultdict(list)
        seen: set[tuple[str, str]] = set()
        for link in links:
            source, target = str(link.get("source") or ""), str(link.get("target") or "")
            if source not in self.nodes or target not in self.nodes or (source, target) in seen:
                continue
            seen.add((source, target))
            self._incident[source].append(len(self.edges))
            if target != source:
                self._incident[target].append(len(self.edges))
            self.edges.append(Edge(
                source, target, str(link.get("relation") or ""), float(link.get("weight", 1.0)),
                _line(link.get("source_location")),
            ))

    def _neighbours(self, node_id: str) -> Iterable[str]:
        for index in self._incident.get(node_id, ()):
            edge = self.edges[index]
            yield edge.target if edge.source == node_id else edge.source

    def edges_of(self, node_id: str) -> list[Edge]:
        """Links into or out of one node, in graph order."""
        return [self.edges[index] for index in self._incident.get(node_id, ())]

    def edges_among(self, ids: set[str]) -> list[Edge]:
        """Links with both ends in `ids`, in graph order."""
        picked = {index for node_id in ids for index in self._incident.get(node_id, ())
                  if self.edges[index].source in ids and self.edges[index].target in ids}
        return [self.edges[index] for index in sorted(picked)]

    def neighbourhood(self, centre: str, *, depth: int, allowed: NodeTest, limit: int) -> tuple[list[str], bool]:
        """Breadth-first from `centre` through allowed nodes, nearest first.

        The centre is always included. Returns the IDs and whether `limit` cut the walk short.
        Raises KeyError for an unknown centre.
        """
        if centre not in self.nodes:
            raise KeyError(centre)
        order, seen, frontier = [centre], {centre}, [centre]
        for _ in range(depth):
            reached: list[str] = []
            for node_id in frontier:
                for other in self._neighbours(node_id):
                    if other in seen or not allowed(self.nodes[other]):
                        continue
                    if len(order) >= limit:
                        return order, True
                    seen.add(other)
                    order.append(other)
                    reached.append(other)
            frontier = reached
        return order, False

    def search(self, query: str, *, allowed: NodeTest, preferred: NodeTest, limit: int) -> list[Match]:
        """Nodes whose label, ID or path match `query`, best first.

        At equal score, `preferred` nodes (those the Map shows by default) come first,
        then shorter labels.
        """
        phrase = " ".join(query.replace("\\", "/").lower().split())
        if not phrase:
            return []
        terms = phrase.split()
        scored = []
        for node in self.nodes.values():
            if not allowed(node):
                continue
            score = _match_score(node, phrase, terms)
            if score:
                scored.append((-score, not preferred(node), len(_text(node, "label")), _text(node, "label"), node))
        scored.sort(key=lambda item: item[:4])
        return [Match(node=item[4], score=-item[0], exact=item[0] == -100) for item in scored[:limit]]

"""Embedding tier of the findings scan: documents with similar meaning (Chunk 10, slice 10b).

The hash, clone and near-duplicate tiers find shared wording. This tier finds
documents that cover the same ground in different words. It runs only when
asked (``index scan --semantic``) and only on documents, after the other
tiers:

- Each document is split into paragraph chunks of up to ``CHUNK_CHARS``
  characters, and each chunk is embedded by a local Ollama model. A
  document's vector is the normalised mean of its chunk vectors.
- A pair is reported when each document is among the other's
  ``NEIGHBOURS`` most similar, their cosine similarity is at least
  ``THRESHOLD``, they are in different repositories (by default), and no
  earlier tier already lists both files in one finding.

Document text goes only to an Ollama server on this machine (a loopback
address); anything else is refused. Vectors are cached beside the index in
``embedding-cache.sqlite3``, keyed by model and chunk hash, so a re-scan
embeds only changed text. Like every finding, only locations and scores are
stored.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import sqlite3
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence
from urllib.parse import urlsplit

import numpy as np

from .findings import Finding, Location, SourceFile, fingerprint

DEFAULT_MODEL = "nomic-embed-text"
DEFAULT_OLLAMA_URL = "http://localhost:11434"
CHUNK_CHARS = 2000
# Per document: the first ~8,000 characters stand for the whole. On a CPU-only machine a chunk takes about
# a second to embed, so a cap of 4 cut the first run over 14 repositories from 6,568 chunks to 4,027.
MAX_CHUNKS = 4
MIN_DOC_CHARS = 400
THRESHOLD = 0.92  # calibrated 2026-12-02: 0.92+ pairs were all real overlaps in a sample; 0.90-0.92 about half
NEIGHBOURS = 3
BATCH = 32
TIMEOUT_S = 180
# nomic-embed-text expects a task prefix; "clustering" is its prefix for comparing documents with each other.
_PREFIX = "clustering: "

Embed = Callable[[list[str]], list[list[float]]]


class EmbeddingUnavailable(RuntimeError):
    """The embedding model could not be reached or gave an unusable answer."""


@dataclass(frozen=True)
class SemanticOptions:
    threshold: float = THRESHOLD
    neighbours: int = NEIGHBOURS
    cross_repo_only: bool = True


@dataclass(frozen=True)
class SemanticResult:
    findings: tuple[Finding, ...]
    status: str  # one line for the scan record: what ran, or why it did not


# ------------------------------------------------------------------ embedding


def ollama_embedder(base_url: str = DEFAULT_OLLAMA_URL, model: str = DEFAULT_MODEL) -> Embed:
    """Embed texts with a local Ollama server. Refuses any address that is not this machine."""
    host = urlsplit(base_url).hostname or ""
    if not _is_loopback(host):
        raise EmbeddingUnavailable(f"refusing to send document text to {host or base_url!r}: only a local "
                                   "Ollama (localhost or a loopback address) is allowed")
    url = base_url.rstrip("/") + "/api/embed"

    def embed(texts: list[str]) -> list[list[float]]:
        request = urllib.request.Request(url, data=json.dumps({"model": model, "input": texts}).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
                vectors = json.loads(response.read()).get("embeddings")
        except (OSError, ValueError, urllib.error.URLError) as error:
            raise EmbeddingUnavailable(f"Ollama at {base_url} did not answer: {error}") from error
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise EmbeddingUnavailable(f"Ollama returned no embeddings for model {model!r}")
        return vectors

    return embed


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class VectorCache:
    """Chunk vectors by (model, sha256 of the text sent), in a SQLite file beside the index."""

    def __init__(self, path: Path) -> None:
        self._conn = sqlite3.connect(path)
        self._conn.execute("CREATE TABLE IF NOT EXISTS vectors (model TEXT NOT NULL, sha256 TEXT NOT NULL, "
                           "data BLOB NOT NULL, PRIMARY KEY (model, sha256))")

    def get(self, model: str, digests: Sequence[str]) -> dict[str, np.ndarray]:
        found: dict[str, np.ndarray] = {}
        for start in range(0, len(digests), 500):
            part = list(digests[start:start + 500])
            rows = self._conn.execute(
                f"SELECT sha256, data FROM vectors WHERE model = ? AND sha256 IN ({','.join('?' * len(part))})",
                [model, *part])
            found.update((digest, np.frombuffer(data, dtype=np.float32)) for digest, data in rows)
        return found

    def put(self, model: str, vectors: dict[str, np.ndarray]) -> None:
        with self._conn:
            self._conn.executemany("INSERT OR REPLACE INTO vectors(model, sha256, data) VALUES (?, ?, ?)",
                                   [(model, digest, vector.astype(np.float32).tobytes())
                                    for digest, vector in vectors.items()])

    def close(self) -> None:
        self._conn.close()


def cache_path(index_file: Path) -> Path:
    return index_file.with_name("embedding-cache.sqlite3")


def chunks(text: str) -> list[str]:
    """Paragraph-aligned pieces of at most ``CHUNK_CHARS``; at most ``MAX_CHUNKS`` of them."""
    pieces: list[str] = []
    current = ""
    for paragraph in (" ".join(p.split()) for p in text.split("\n\n")):
        while len(paragraph) > CHUNK_CHARS:  # one very long paragraph: cut it
            if current:
                pieces.append(current)
                current = ""
            pieces.append(paragraph[:CHUNK_CHARS])
            paragraph = paragraph[CHUNK_CHARS:]
        if current and len(current) + 1 + len(paragraph) > CHUNK_CHARS:
            pieces.append(current)
            current = ""
        current = f"{current} {paragraph}".strip()
    if current:
        pieces.append(current)
    return pieces[:MAX_CHUNKS]


def document_vectors(docs: Sequence[SourceFile], embed: Embed, cache: VectorCache,
                     model: str) -> tuple[list[SourceFile], np.ndarray]:
    """The documents long enough to compare and one unit vector each (rows of the matrix)."""
    kept = [doc for doc in docs if len(doc.text.strip()) >= MIN_DOC_CHARS]
    texts = {doc.key: [_PREFIX + piece for piece in chunks(doc.text)] for doc in kept}
    vectors = _chunk_vectors({text for pieces in texts.values() for text in pieces}, embed, cache, model)
    rows = [_unit(np.mean([vectors[text] for text in texts[doc.key]], axis=0)) for doc in kept]
    return kept, np.vstack(rows) if rows else np.zeros((0, 0), dtype=np.float32)


def _chunk_vectors(texts: set[str], embed: Embed, cache: VectorCache, model: str) -> dict[str, np.ndarray]:
    """A unit vector per text: from the cache, else embedded in batches and cached as each batch returns."""
    digest = {text: hashlib.sha256(text.encode()).hexdigest() for text in texts}
    known = cache.get(model, sorted(set(digest.values())))
    missing = sorted(text for text, sha in digest.items() if sha not in known)
    for start in range(0, len(missing), BATCH):
        batch = missing[start:start + BATCH]
        fresh = {digest[text]: _unit(np.asarray(vector, dtype=np.float32)) for text, vector in zip(batch, embed(batch))}
        cache.put(model, fresh)
        known.update(fresh)
    return {text: known[sha] for text, sha in digest.items()}


def _unit(vector: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vector))
    return vector / norm if norm else vector


# --------------------------------------------------------------------- pairs


def mutual_neighbours(matrix: np.ndarray, neighbours: int, threshold: float,
                      allowed: Callable[[int, int], bool]) -> list[tuple[int, int, float]]:
    """Pairs (i < j) where each is among the other's ``neighbours`` most similar allowed rows."""
    if len(matrix) < 2:
        return []
    similarity = matrix @ matrix.T
    np.fill_diagonal(similarity, -1.0)
    top = [_top_allowed(i, np.argsort(-row), neighbours, allowed) for i, row in enumerate(similarity)]
    return sorted(
        ((i, j, float(similarity[i, j])) for i in range(len(matrix)) for j in top[i]
         if i < j and i in top[j] and similarity[i, j] >= threshold),
        key=lambda pair: -pair[2],
    )


def _top_allowed(i: int, order: np.ndarray, neighbours: int, allowed: Callable[[int, int], bool]) -> set[int]:
    chosen: set[int] = set()
    for j in order:
        if len(chosen) == neighbours:
            break
        if int(j) != i and allowed(i, int(j)):
            chosen.add(int(j))
    return chosen


def explained_pairs(earlier: Sequence[Finding]) -> set[frozenset[str]]:
    """File pairs that an earlier overlap finding already lists together."""
    pairs: set[frozenset[str]] = set()
    for finding in earlier:
        if finding.kind != "overlap":
            continue
        keys = sorted({f"{loc.repo}:{loc.path}" for loc in finding.locations})
        pairs.update(frozenset((a, b)) for n, a in enumerate(keys) for b in keys[n + 1:])
    return pairs


def semantic_tier(docs: Sequence[SourceFile], earlier: Sequence[Finding], embed: Embed, cache: VectorCache,
                  model: str = DEFAULT_MODEL, options: SemanticOptions = SemanticOptions()) -> list[Finding]:
    kept, matrix = document_vectors(docs, embed, cache, model)
    explained = explained_pairs(earlier)

    def allowed(i: int, j: int) -> bool:
        a, b = kept[i], kept[j]
        if options.cross_repo_only and a.repo == b.repo:
            return False
        return frozenset((a.key, b.key)) not in explained

    findings = []
    for i, j, score in mutual_neighbours(matrix, options.neighbours, options.threshold, allowed):
        a, b = sorted((kept[i], kept[j]), key=lambda doc: doc.key)
        findings.append(Finding(
            "overlap", "semantic", fingerprint("semantic", a.key, b.key),
            (Location(a.repo, a.path), Location(b.repo, b.path)), round(score, 3),
            "Compare the two: if they cover the same ground, keep one as the source and link to it from the other.",
            f"similar meaning ({score:.2f} cosine, {model}); no shared wording found by the other tiers",
        ))
    return findings


def make_tier(index_file: Path, base_url: str = DEFAULT_OLLAMA_URL, model: str = DEFAULT_MODEL,
              options: SemanticOptions = SemanticOptions()
              ) -> Callable[[Sequence[SourceFile], Sequence[Finding]], SemanticResult]:
    """The tier as ``findings.scan`` calls it. Failures become a status line, not an exception."""

    def run(files: Sequence[SourceFile], earlier: Sequence[Finding]) -> SemanticResult:
        docs = [f for f in files if f.category == "doc"]
        try:
            embed = ollama_embedder(base_url, model)
            cache = VectorCache(cache_path(index_file))
            try:
                found = semantic_tier(docs, earlier, embed, cache, model, options)
            finally:
                cache.close()
        except EmbeddingUnavailable as error:
            return SemanticResult((), f"not run: {error}")
        return SemanticResult(tuple(found), f"{model}, threshold {options.threshold}, "
                                            f"{len(found)} pairs from {len(docs)} documents")

    return run

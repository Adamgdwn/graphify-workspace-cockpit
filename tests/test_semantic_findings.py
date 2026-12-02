from __future__ import annotations

from pathlib import Path

import pytest

from backend.services import findings as fs
from backend.services import lookup_index as index
from backend.services import lookup_query as lq
from backend.services import semantic_findings as sf
from lookup_fixtures import build_index

TOPICS = ("billing", "deploy", "garden", "poetry")


def fake_embedder(calls: list[int]):
    """A vector per text from its topic words, so similar topics give similar vectors."""

    def embed(texts: list[str]) -> list[list[float]]:
        calls.append(len(texts))
        assert all(text.startswith("clustering: ") for text in texts)
        return [[text.count(topic) + 0.01 * position for position, topic in enumerate(TOPICS)] for text in texts]

    return embed


def doc(repo: str, path: str, *topics: str) -> fs.SourceFile:
    words = " ".join(f"{topic} notes" for topic in topics)
    return fs.SourceFile(repo, path, "\n\n".join([words] * 30))


def test_chunks_follow_paragraphs_cut_long_ones_and_stop_at_the_cap() -> None:
    assert sf.chunks("one\n\ntwo") == ["one two"]
    pieces = sf.chunks("\n\n".join(["x" * 1500] * 3))
    assert [len(p) for p in pieces] == [1500, 1500, 1500]
    assert [len(p) for p in sf.chunks("y" * 4500)] == [2000, 2000, 500]
    assert len(sf.chunks("\n\n".join(["z" * 1900] * 20))) == sf.MAX_CHUNKS


def test_only_a_local_ollama_is_used() -> None:
    with pytest.raises(sf.EmbeddingUnavailable, match="only a local Ollama"):
        sf.ollama_embedder("http://models.example.com:11434")
    sf.ollama_embedder("http://127.0.0.1:11434")
    sf.ollama_embedder("http://[::1]:11434")
    with pytest.raises(sf.EmbeddingUnavailable, match="did not answer"):
        sf.ollama_embedder("http://127.0.0.1:9")(["clustering: x"])


def test_semantic_pairs_are_mutual_cross_repo_and_unexplained(tmp_path: Path) -> None:
    docs = [
        doc("alpha", "docs/billing.md", "billing"),
        doc("beta", "notes/invoices.md", "billing"),
        doc("alpha", "docs/billing-old.md", "billing"),  # same repository as the first: not reported
        doc("alpha", "docs/deploy.md", "deploy"),
        doc("beta", "ops/release.md", "deploy"),  # explained by an earlier finding below
        doc("gamma", "garden.md", "garden"),
        doc("gamma", "short.md", "poetry"),
    ]
    docs[-1] = fs.SourceFile("gamma", "short.md", "poetry")  # too short to compare
    earlier = [fs.Finding("overlap", "near_duplicate", "near_duplicate:1",
                          (fs.Location("alpha", "docs/deploy.md"), fs.Location("beta", "ops/release.md")),
                          0.6, "Merge.", "2 documents")]
    calls: list[int] = []
    cache = sf.VectorCache(tmp_path / "cache.sqlite3")

    found = sf.semantic_tier(docs, earlier, fake_embedder(calls), cache)
    assert {tuple(loc.handle() for loc in f.locations) for f in found} == {
        ("alpha:docs/billing-old.md", "beta:notes/invoices.md"),
        ("alpha:docs/billing.md", "beta:notes/invoices.md"),
    }
    assert all(f.method == "semantic" and f.score >= sf.THRESHOLD for f in found)
    assert found[0].fingerprint.startswith("semantic:")

    again = sf.semantic_tier(docs, earlier, fake_embedder(calls := []), cache)  # every chunk is cached now
    assert calls == [] and [f.fingerprint for f in again] == [f.fingerprint for f in found]

    within = sf.semantic_tier(docs, [], fake_embedder([]), cache, options=sf.SemanticOptions(cross_repo_only=False))
    assert ("alpha:docs/deploy.md", "beta:ops/release.md") in {
        tuple(loc.handle() for loc in f.locations) for f in within}
    cache.close()


def test_scan_records_why_the_tier_did_not_run(tmp_path: Path) -> None:
    db_path = build_index(tmp_path)
    run = sf.make_tier(db_path, "http://127.0.0.1:9")
    outcome = run([doc("alpha", "a.md", "billing")], [])
    assert outcome.findings == () and outcome.status.startswith("not run: Ollama at http://127.0.0.1:9")

    writer = index.connect(db_path)
    fs.write_findings(writer, fs.ScanResult((), {}, 3, 0, (), "2026-12-02T12:00:00+00:00", outcome.status))
    writer.close()
    conn = lq.open_index(db_path)
    assert "semantic tier: not run: Ollama" in lq.findings(conn, "overlap").text()
    assert lq.findings_report(conn)["scan"]["semantic"].startswith("not run")
    conn.close()


def test_cli_scan_with_semantic_reports_the_tier(tmp_path: Path, monkeypatch, capsys) -> None:
    from backend import lookup

    db_path = build_index(tmp_path)
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9")
    assert lookup.main(["--index", str(db_path), "index", "scan", "--semantic"]) == 0
    # These fixture repositories are not git repositories, so no documents are read and Ollama is never called.
    expected = f"semantic tier: nomic-embed-text, threshold {sf.THRESHOLD}, 0 pairs from 0 documents"
    assert expected in capsys.readouterr().out
    monkeypatch.setenv("OLLAMA_URL", "http://models.example.com")
    assert lookup.main(["--index", str(db_path), "index", "scan", "--semantic"]) == 0
    assert "only a local Ollama" in capsys.readouterr().out

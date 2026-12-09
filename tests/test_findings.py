"""The findings pipeline: overlap tiers, gap checks, storage, baseline and the CLI."""

from __future__ import annotations

import json
import random
import subprocess
from pathlib import Path

import pytest

from backend import lookup
from backend.services import findings as fs
from backend.services import lookup_index as index
from backend.services import lookup_query as lq
from lookup_fixtures import node

GUIDE = "\n".join(f"Step {i}: review the {word} list, confirm each owner, and record the outcome in the log."
                  for i, word in enumerate(["intake", "risk", "release", "budget", "vendor", "access"]))
SHARED_SECTION = "## Evidence rules\n\n" + " ".join(
    f"Rule {i} says every claim needs a source, a date and the person who checked it." for i in range(8))
FUNCTION = """
def reconcile(ledger, payments):
    totals = {}
    for entry in ledger:
        key = (entry.account, entry.period)
        totals[key] = totals.get(key, 0) + entry.amount
    for payment in payments:
        key = (payment.account, payment.period)
        if key not in totals:
            raise KeyError("unknown account")
        totals[key] -= payment.amount
    return {key: value for key, value in totals.items() if value != 0}


def summarise(balances, threshold=10):
    report = []
    for (account, period), value in sorted(balances.items()):
        status = "over" if value > threshold else "under" if value < -threshold else "near"
        report.append({"account": account, "period": period, "value": round(value, 2), "status": status})
    flagged = [row for row in report if row["status"] != "near"]
    return {"rows": report, "flagged": len(flagged), "largest": max((abs(r["value"]) for r in report), default=0)}
"""


def _prose(seed: int, lines: int = 10) -> str:
    """Varied filler text, so two documents differ apart from what a test shares."""
    rng = random.Random(seed)
    return "\n".join(" ".join(f"word{rng.randrange(5000)}" for _ in range(12)) for _ in range(lines))


def _file(repo: str, path: str, text: str) -> fs.SourceFile:
    return fs.SourceFile(repo, path, text)


def _methods(found: list[fs.Finding]) -> list[tuple[str, tuple[str, ...]]]:
    return [(f.method, tuple(loc.handle() for loc in f.locations)) for f in found]


# ------------------------------------------------------------------- tiers


def test_identical_files_are_one_exact_finding_and_explain_the_lower_tiers() -> None:
    found = fs.find_overlaps([
        _file("alpha", "docs/guide.md", GUIDE + "\n\n" + SHARED_SECTION),
        _file("beta", "guide.md", GUIDE + "\n\n" + SHARED_SECTION),
        _file("alpha", "short.md", "too short"), _file("beta", "short.md", "too short"),
    ])
    assert _methods(found) == [("exact_file", ("alpha:docs/guide.md", "beta:guide.md"))]
    assert found[0].action.startswith("Keep one source") and found[0].score == 1.0

    same_repo = fs.find_overlaps([_file("alpha", "a.md", GUIDE), _file("alpha", "b.md", GUIDE)])
    assert same_repo[0].action.startswith("Delete the extra copy")


def test_a_shared_section_is_found_with_its_lines() -> None:
    found = fs.find_overlaps([
        _file("alpha", "a.md", "# Policy A\n\n" + _prose(1) + "\n\n" + SHARED_SECTION + "\n\n## Next\n\nalpha only"),
        _file("beta", "b.md", "# Different\n\n" + _prose(2) + "\n\n" + SHARED_SECTION),
    ])
    assert _methods(found) == [("exact_section", ("alpha:a.md:14-16", "beta:b.md:14-16"))]  # heading to body
    assert "Evidence rules" in found[0].detail


def test_copied_code_is_a_token_clone_even_with_different_strings() -> None:
    other = FUNCTION.replace('"unknown account"', '"no such account"')
    found = fs.find_overlaps([
        _file("alpha", "app/books.py", "import os\n\n" + FUNCTION + "\n\ndef alpha_only():\n    return os.sep\n"),
        _file("beta", "lib/money.py", "# copied\n" + other + "\nVALUE = 3\n"),
    ])
    assert [f.method for f in found] == ["token_clone"]
    assert [loc.repo for loc in found[0].locations] == ["alpha", "beta"]
    assert found[0].locations[0].start >= 3 and found[0].action.startswith("Move the shared code")


def test_a_lightly_edited_document_is_a_near_duplicate_not_a_list_of_sections() -> None:
    base = "# Handbook\n\n" + GUIDE + "\n\n" + SHARED_SECTION
    edited = base.replace("Step 2", "Step two").replace("vendor", "supplier")
    found = fs.find_overlaps([_file("alpha", "handbook.md", base), _file("beta", "handbook.md", edited)])
    assert _methods(found) == [("near_duplicate", ("alpha:handbook.md", "beta:handbook.md"))]
    assert found[0].score >= fs.NEAR_DUPLICATE_SCORE


def test_one_block_in_several_files_is_one_finding() -> None:
    files = [_file(f"r{i}", f"tools/t{i}.py", f"# tool {i}\n" + FUNCTION + f"\n\ndef own_{i}():\n    return {i}\n")
             for i in range(4)]
    found = fs.find_overlaps(files)
    assert [(f.method, len(f.locations)) for f in found] == [("token_clone", 4)]
    assert "in 4 files" in found[0].detail


def test_fingerprints_in_many_files_are_boilerplate() -> None:
    def classes(files: list[fs.SourceFile]) -> list[fs.CloneClass]:
        return fs.clone_classes(files, fs.code_tokens, fs.CODE_K, fs.CODE_WINDOW, fs.CODE_MIN_SHARED)

    files = [_file(f"r{i}", "x.py", FUNCTION + f"\nVALUE_{i} = {i}\n") for i in range(fs.BOILERPLATE_FILES + 1)]
    assert classes(files) == []
    assert classes(files[:3])


def test_winnowing_is_stable_and_catches_any_long_shared_run() -> None:
    rng = random.Random(9)
    words = [f"w{rng.randrange(400)}" for _ in range(600)]
    tokens = [(word, line) for line, word in enumerate(words, start=1)]
    first = fs.winnow(tokens, 10, 6)
    assert first == fs.winnow(tokens, 10, 6) and 0 < len(first) < len(tokens)
    run = tokens[200:200 + 10 + 6 - 1]  # k + window - 1 tokens guarantee a shared fingerprint
    other = [(f"z{i}", i) for i in range(50)] + run + [(f"y{i}", i) for i in range(50)]
    assert {h for h, _ in first} & {h for h, _ in fs.winnow(other, 10, 6)}
    assert fs.winnow(tokens[:5], 10, 6) == []


def test_markdown_headings_inside_code_fences_do_not_split_sections() -> None:
    text = "# Top\n\nintro\n\n```bash\n# not a heading\n```\n\n## Second\n\nbody\n"
    assert [(start, end, heading) for start, end, heading, _ in fs.markdown_sections(text)] == [
        (1, 7, "# Top"), (9, 11, "## Second")]


def test_secret_like_generated_and_binary_paths_are_never_read() -> None:
    for path in (".env", "config/.env.local", "id_rsa", "certs/site.pem", "deploy/credentials.json",
                 "app/secrets.yaml", "graphify-out/graph.json", "web/node_modules/x/index.js", "package-lock.json",
                 "static/app.min.js", "logo.png"):
        assert not fs.wanted_path(path), path
    for path in ("app/main.py", "docs/guide.md", "web/src/App.tsx", "config/settings.yaml"):
        assert fs.wanted_path(path), path


# ------------------------------------------------------------- gap checks


def test_manifest_skips_and_adds_checks_and_rejects_typos(tmp_path: Path) -> None:
    assert fs.load_manifest(tmp_path / "absent.json") == fs.default_manifest()
    assert "ci" not in fs.default_manifest().checks and "tests" in fs.default_manifest().checks

    path = tmp_path / "findings-manifest.json"
    path.write_text(json.dumps({"repos": {"site": {"skip": ["graph_not_committed"], "add": ["ci"]}}}))
    manifest = fs.load_manifest(path)
    assert not manifest.applies("site", "graph_not_committed") and manifest.applies("site", "ci")
    assert manifest.applies("other", "graph_not_committed") and not manifest.applies("other", "ci")

    path.write_text(json.dumps({"repos": {"site": {"skip": ["test"]}}}))
    with pytest.raises(ValueError, match="unknown checks \\['test'\\]"):
        fs.load_manifest(path)


def test_checks_pass_fail_skip_or_stay_unknown(tmp_path: Path) -> None:
    listings = [
        fs.RepoListing("good", tmp_path, ("README.md", "AGENTS.md", "tests/test_a.py", ".github/workflows/ci.yml")),
        fs.RepoListing("bare", tmp_path, ("src/app.ts", "graphify-out/graph.json", "docs/README.md")),
        fs.RepoListing("lost", tmp_path, None),
    ]
    manifest = fs.Manifest(("readme", "tests", "graph_not_committed", "graph_current"), add={"good": frozenset({"ci"})})
    statuses = fs.run_checks(listings, manifest, {"good": (), "bare": ("HEAD moved",), "lost": ()})
    assert {check: statuses[("good", check)] for check in ("readme", "tests", "ci", "graph_current", "license")} == {
        "readme": "pass", "tests": "pass", "ci": "pass", "graph_current": "pass", "license": "skip"}
    assert [check for (repo, check), s in sorted(statuses.items()) if repo == "bare" and s == "fail"] == [
        "graph_current", "graph_not_committed", "readme", "tests"]
    assert statuses[("lost", "readme")] == "unknown"
    gaps = fs.gap_findings(statuses)
    assert gaps[0].fingerprint == "gap:bare:graph_current" and gaps[0].locations == (fs.Location("bare"),)


# --------------------------------------------------------------- end to end


def _git_repo(root: Path, files: dict[str, str]) -> Path:
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    graph = root / "graphify-out" / "graph.json"  # written after add: present but not tracked
    graph.parent.mkdir()
    graph.write_text(json.dumps({"graph": {"graphify_version": "0.9.124"}, "links": [],
                                 "nodes": [node("readme", "README.md", "README.md", 1, file_type="document")]}))
    return root


def test_scan_stores_findings_and_the_baseline_hides_known_ones(tmp_path: Path, capsys) -> None:
    secret = "API_TOKEN=" + "x" * 300
    alpha = _git_repo(tmp_path / "alpha", {"README.md": GUIDE, "AGENTS.md": "rules", "tests/test_a.py": FUNCTION,
                                           ".env": secret})
    beta = _git_repo(tmp_path / "beta", {"docs/guide.md": GUIDE, "lib/money.py": FUNCTION + "\nX = 1\n",
                                         ".env": secret})
    db_path = tmp_path / "state" / "lookup-index.sqlite3"
    conn = index.connect(db_path)
    for root in (alpha, beta):
        index.build_repo(conn, root.name, root)
    conn.close()

    argv = ["--index", str(db_path)]
    assert lookup.main([*argv, "index", "scan"]) == 0
    printed = capsys.readouterr().out
    assert "compared 5 files (2 skipped)" in printed  # both .env files skipped unread and "exact_file 1" in printed and "token_clone 1" in printed

    assert lookup.main([*argv, "findings", "overlap"]) == 0
    text = capsys.readouterr().out
    assert "alpha:README.md  [exact_file]" in text and "token_clone" in text and ".env" not in text

    assert lookup.main([*argv, "findings", "gap"]) == 0
    gaps = capsys.readouterr().out
    assert "beta  [checks]  (fails agent_instructions, readme, tests; 2 pass, 3 skip)" in gaps
    assert "alpha  [checks]" not in gaps  # passes every default check

    assert lookup.main([*argv, "index", "baseline"]) == 0
    assert "recorded 5 findings as known" in capsys.readouterr().out  # 2 overlaps and 3 failed checks
    assert lookup.main([*argv, "findings", "overlap"]) == 0
    assert "nothing found" in capsys.readouterr().out

    (beta / "notes.md").write_text(GUIDE, encoding="utf-8")
    subprocess.run(["git", "-C", str(beta), "add", "notes.md"], check=True)
    assert lookup.main([*argv, "index", "scan"]) == 0
    capsys.readouterr()
    assert lookup.main([*argv, "findings", "overlap"]) == 0
    fresh = capsys.readouterr().out
    # A third copy changes the group, so it shows as new; the known clone stays hidden.
    assert "3 identical files" in fresh and "1 known finding hidden" in fresh
    assert lookup.main([*argv, "findings", "overlap", "--all"]) == 0
    assert "token_clone" in capsys.readouterr().out


def test_a_failed_write_keeps_the_previous_findings(tmp_path: Path, monkeypatch) -> None:
    conn = index.connect(tmp_path / "i.sqlite3")
    first = fs.ScanResult((fs.Finding("gap", "check:readme", "gap:a:readme", (fs.Location("a"),), 1.0, "x", "y"),),
                          {("a", "readme"): "fail"}, 1, 0, (), "2026-12-02T00:00:00+00:00")
    fs.write_findings(conn, first)
    broken = fs.ScanResult(first.findings, {("a", "readme"): "broken"}, 1, 0, (), "2026-12-02T01:00:00+00:00")
    with pytest.raises(Exception):
        fs.write_findings(conn, broken)  # the status CHECK constraint fails after the deletes
    assert conn.execute("SELECT count(*) FROM findings").fetchone()[0] == 1
    assert conn.execute("SELECT value FROM findings_scan WHERE key = 'scanned_at'").fetchone()[0].startswith(
        "2026-12-02T00")
    conn.close()


# ----------------------------------------------------------- plain folders (M2)


def test_a_plain_folder_is_walked_under_the_same_rules_without_opening_cloud_only_files(
        tmp_path: Path, monkeypatch) -> None:
    from backend.services import working_copies as wc

    folder = tmp_path / "notes"
    files = {"guide.md": GUIDE, "deep/copy.md": GUIDE, "node_modules/pkg/index.js": FUNCTION, ".hidden/x.md": GUIDE,
             ".env": "TOKEN=x", "credentials/keys.md": GUIDE, "photo.png": "binary", "cloud.md": GUIDE + "z" * 777}
    for rel, text in files.items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_text(text, encoding="utf-8")
    real_attrs = wc.stat_attrs
    cloud_size = (folder / "cloud.md").stat().st_size  # unique, so the stand-in below marks only this file

    def attrs(stat):  # mark one file as a cloud-only placeholder
        return real_attrs(stat) | (wc._OFFLINE if stat.st_size == cloud_size else 0)

    monkeypatch.setattr(wc, "stat_attrs", attrs)
    listing = fs.list_repo("notes", folder)
    assert listing.git is False
    assert listing.paths == ("deep/copy.md", "guide.md")
    assert len(fs.list_folder(folder, limit=1)) == 1
    assert fs.list_repo("missing", tmp_path / "nowhere").paths is None


def test_checks_are_about_code_projects_so_a_plain_folder_skips_them(tmp_path: Path) -> None:
    listings = [fs.RepoListing("docs", tmp_path, ("a.md",), git=False)]
    statuses = fs.run_checks(listings, fs.default_manifest(), {"docs": ()})
    assert set(statuses.values()) == {"skip"} and fs.gap_findings(statuses) == []

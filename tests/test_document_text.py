"""Business document text (plan slice M2, groups A and B): read locally, never cloud-only, searched and compared."""

from __future__ import annotations

import json
import random
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

from backend import lookup
from backend.services import business_documents as documents
from backend.services import document_text as dt
from backend.services import findings as fs
from backend.services import lookup_index as index
from backend.services import project_pairs as pp
from backend.state_store import write_json_atomic
from lookup_fixtures import build_index
from test_business_documents import _opening_spy
from test_working_copies import _offline, _settled, _write

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _prose(seed: int, lines: int = 30) -> str:
    rng = random.Random(seed)
    return "\n".join(" ".join(f"term{rng.randrange(5000)}" for _ in range(12)) for _ in range(lines))


def _zip(path: Path, parts: dict[str, str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, xml in parts.items():
            archive.writestr(name, xml)
    return path


def _docx(path: Path, *paragraphs: str) -> Path:
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    return _zip(path, {"word/document.xml": f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>'})


def _pdf(path: Path, text: str) -> Path:
    """A one-page PDF with ``text`` in Helvetica, built by hand so the test needs no PDF writer."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out)
    return path


# ------------------------------------------------------------------ readers


def test_each_type_gives_its_visible_text_in_reading_order(tmp_path: Path) -> None:
    docx = _docx(tmp_path / "a.docx", "Pump station scope", "Second paragraph")
    pptx = _zip(tmp_path / "b.pptx", {
        f"ppt/slides/slide{n}.xml": f'<p:sld xmlns:p="p" xmlns:a="{A}"><a:p><a:r><a:t>Slide {n}</a:t></a:r></a:p></p:sld>'
        for n in (10, 2)})
    xlsx = _zip(tmp_path / "c.xlsx", {
        "xl/sharedStrings.xml": f'<sst xmlns="{S}"><si><t>Budget line</t></si><si><r><t>Two </t></r><r><t>runs</t></r></si></sst>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{S}"><sheetData><row><c t="s"><v>0</v></c>'
                                    f'<c t="inlineStr"><is><t>Inline note</t></is></c><c><v>42</v></c></row></sheetData></worksheet>'})
    html = tmp_path / "d.html"
    html.write_text("<html><style>p{}</style><script>var x=1</script><p>Visible &amp; kept</p></html>", encoding="utf-8")
    text = tmp_path / "e.txt"
    text.write_bytes("caf\xe9 in cp1252".encode("cp1252"))

    assert dt.normalise(dt.extract(docx, ".docx")) == "Pump station scope\nSecond paragraph"
    assert dt.normalise(dt.extract(pptx, ".pptx")) == "Slide 2\nSlide 10"
    assert dt.normalise(dt.extract(xlsx, ".xlsx")) == "Budget line\nTwo runs\nInline note"
    assert dt.normalise(dt.extract(html, ".html")) == "Visible & kept"
    assert dt.normalise(dt.extract(text, ".txt")) == "café in cp1252"
    assert "Harbour pump proposal" in dt.extract(_pdf(tmp_path / "f.pdf", "Harbour pump proposal"), ".pdf")


def test_a_damaged_file_is_recorded_not_fatal(tmp_path: Path) -> None:
    broken = tmp_path / "broken.docx"
    broken.write_bytes(b"not a zip")
    listed = documents.Document("org", "broken.docx", broken.stat().st_size, broken.stat().st_mtime_ns, False)
    assert dt.read_document(tmp_path, listed) == dt.Read(dt.UNREADABLE)
    changed = documents.Document("org", "broken.docx", 1, broken.stat().st_mtime_ns, False)
    assert dt.read_document(tmp_path, changed) is None  # no longer what the listing saw: left for the next scan


# ------------------------------------------------------------------ the run


@pytest.fixture
def org(tmp_path: Path) -> dict:
    root = tmp_path / "org"
    guide = _prose(1)
    _write(root, {
        "Policies/Travel policy.md": guide,
        "Archive/Travel policy (old).md": guide,  # the same text in another folder
        "Notes/readme.txt": "Short note about the harbour pump station.",
        "Finance/Cloud budget.txt": "never read: cloud-only",
    })
    near = _prose(2).split("\n")
    _write(root, {"Drafts/Plan v1.md": "\n".join(near), "Drafts/Plan v2.md": "\n".join(near[:-3] + [_prose(3, 3)])})
    _docx(root / "Clients/Harbour Works/Scope.docx", "Harbour Works pump station scope of work", "Valves and controls")
    _pdf(root / "Clients/Harbour Works/Quote.pdf", "Quote for the pump station retrofit")
    cloud = root / "Finance" / "Cloud budget.txt"
    cloud = cloud if _offline(cloud) else None
    _settled(root)
    db = build_index(tmp_path / "index")
    (db.with_name("working-copy-roots.json")).write_text(json.dumps({"roots": [
        {"label": "org", "path": str(root), "mode": "metadata"}]}))
    lookup.main(["--index", str(db), "documents", "scan"])
    return {"root": root, "db": db, "cloud": cloud}


def _run(org: dict, capsys=None) -> dt.TextRun:
    with closing(index.connect(org["db"])) as conn:
        return dt.refresh_text(org["db"], verify=True, report=lambda _line: None, index=conn)


def test_local_documents_are_read_once_and_cloud_only_ones_never(org: dict, monkeypatch) -> None:
    opened = _opening_spy(monkeypatch, org["root"] / "Finance")
    first = _run(org)
    assert first.read == (7 if org["cloud"] else 8) and first.statuses[dt.READ] == first.read
    assert opened == []  # the cloud-only file was not opened, and nothing else under Finance is readable text
    with closing(dt._open(dt.text_path(org["db"]))) as conn:
        stored = {path for (path,) in conn.execute("SELECT path FROM texts")}
    assert ("Finance/Cloud budget.txt" in stored) is (org["cloud"] is None)

    again = _run(org)
    assert (again.read, again.kept, again.removed) == (0, first.read, 0)

    (org["root"] / "Notes/readme.txt").write_text("Changed note about valves.", encoding="utf-8")
    (org["root"] / "Drafts/Plan v2.md").unlink()
    _settled(org["root"])
    lookup.main(["--index", str(org["db"]), "documents", "scan"])
    third = _run(org)
    assert (third.read, third.removed) == (1, 1)


def test_documents_that_repeat_are_overlaps_inside_the_folder(org: dict, tmp_path: Path) -> None:
    run = _run(org)
    assert run.findings == 2
    with closing(index.connect(org["db"])) as conn:
        rows = conn.execute("SELECT f.method, l.path FROM findings f JOIN finding_locations l USING (finding_id) "
                            "WHERE f.method LIKE 'document_%' ORDER BY f.method, l.path").fetchall()
        assert rows == [("document_copy", "Archive/Travel policy (old).md"), ("document_copy", "Policies/Travel policy.md"),
                        ("document_near", "Drafts/Plan v1.md"), ("document_near", "Drafts/Plan v2.md")]
        # The code overlap scan replaces its own findings and keeps these.
        fs.write_findings(conn, fs.ScanResult((), {}, 0, 0, (), "2026-12-09T00:00:00+00:00"))
        assert conn.execute("SELECT COUNT(*) FROM findings WHERE method LIKE 'document_%'").fetchone()[0] == 2
        store = pp.DecisionStore(tmp_path / "pairs.json", write_json_atomic)
        assert pp.list_pairs(conn, store)["within"] == [
            {"project": "org", "overlaps": 2, "methods": {"document_copy": 1, "document_near": 1}, "decided": 0}]
        detail = pp.pair_detail(conn, store, "org", "org")
        assert {area["area"] for area in detail["shared"]} == {"Drafts", "Archive"}
        assert pp.document_area("Clients/Harbour Works/Site/plan.pdf") == "Clients/Harbour Works"


def test_search_lists_text_matches_after_name_matches_with_a_snippet(org: dict) -> None:
    _run(org)
    answer = documents.search(documents.listing_path(org["db"]), "pump station")
    by_handle = {item.handle: item for item in answer.items}
    scope = by_handle["org:Clients/Harbour Works/Scope.docx"]
    assert 'text: "Harbour Works pump station scope of work' in scope.note
    assert "org:Clients/Harbour Works/Quote.pdf" in by_handle
    assert any("text of 8 local documents" in line or "text of 7 local documents" in line for line in answer.freshness)

    named = documents.search(documents.listing_path(org["db"]), "travel policy")
    assert {item.handle for item in named.items[:2]} == {"org:Archive/Travel policy (old).md", "org:Policies/Travel policy.md"}


def test_before_the_first_read_search_still_answers_from_names(org: dict) -> None:
    answer = documents.search(documents.listing_path(org["db"]), "valves")
    assert answer.status == "nothing_found" and not any("text of" in line for line in answer.freshness)


def test_text_must_not_be_stored_inside_a_document_folder(org: dict) -> None:
    inside = org["root"] / "state" / "lookup-index.sqlite3"
    inside.parent.mkdir()
    (inside.with_name("working-copy-roots.json")).write_text(json.dumps({"roots": [
        {"label": "org", "path": str(org["root"]), "mode": "metadata"}]}))
    with pytest.raises(documents.ScanConfigurationError):
        dt.refresh_text(inside, verify=False, report=lambda _line: None)

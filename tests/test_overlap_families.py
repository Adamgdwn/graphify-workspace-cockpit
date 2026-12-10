"""Repeated code: overlap findings grouped by the set of projects that hold a copy."""

from __future__ import annotations

from backend.services.overlap_families import FILES_PER_FAMILY, family_id, overlap_families


def finding(fingerprint: str, *places: tuple[str, str], method: str = "exact_file", known: bool = False) -> dict:
    return {"fingerprint": fingerprint, "method": method, "score": 1.0, "known": known,
            "locations": [{"repo": repo, "path": path} for repo, path in places]}


ON_MAP = {"web", "admin", "shop", "docs-site"}


def folder_of(project: str) -> str | None:
    return "code" if project in ON_MAP else None


def test_findings_held_by_the_same_projects_form_one_family_ranked_by_extra_copies() -> None:
    ui = [finding(f"ui{n}", ("web", f"src/components/ui/{name}"), ("admin", f"app/components/ui/{name}"),
                  ("shop", f"components/ui/{name}"))
          for n, name in enumerate(["button.tsx", "card.tsx", "button.tsx"])]
    pair = [finding("p1", ("web", "lib/auth.ts"), ("docs-site", "lib/auth.ts"))]

    answer = overlap_families(ui + pair, include=lambda f: True, folder_of=folder_of)

    first, second = answer["families"]
    assert first["id"] == family_id(["web", "admin", "shop"])
    assert first["projects"] == ["admin", "shop", "web"]
    assert (first["files"], first["copies"], first["extra_copies"]) == (3, 9, 6)
    assert first["names"][0] == "button.tsx"
    assert first["folders"][0] == {"folder": "components/ui", "files": 3}
    assert sorted(first["fingerprints"]) == ["ui0", "ui1", "ui2"]
    assert first["listed"][0]["places"][0] == {"project": "web", "path": "src/components/ui/button.tsx"}
    assert (second["files"], second["extra_copies"], second["projects"]) == (1, 1, ["docs-site", "web"])
    assert {p["name"]: p["families"] for p in answer["projects"]} == {"admin": 1, "docs-site": 1, "shop": 1, "web": 2}


def test_copies_inside_one_project_are_counted_for_it_not_made_a_family() -> None:
    answer = overlap_families(
        [finding("d1", ("docs-site", "a.md"), ("docs-site", "old/a.md")),
         finding("d2", ("docs-site", "b.md"), ("docs-site", "old/b.md"))],
        include=lambda f: True, folder_of=folder_of)

    assert answer["families"] == []
    assert answer["projects"] == [{"id": "project:docs-site", "name": "docs-site", "folder": "code", "families": 0, "inside": 2}]


def test_excluded_findings_and_families_off_the_map_are_left_out() -> None:
    answer = overlap_families(
        [finding("k1", ("web", "a.py"), ("shop", "a.py"), known=True),
         finding("far", ("elsewhere", "x.py"), ("archive", "x.py"))],
        include=lambda f: not f["known"], folder_of=folder_of)

    assert answer["families"] == [] and answer["projects"] == []
    assert answer["left_off"] == 1


def test_a_large_family_lists_a_bounded_number_of_files_but_marks_them_all() -> None:
    many = [finding(f"f{n:04d}", ("web", f"f{n}.py"), ("shop", f"f{n}.py")) for n in range(FILES_PER_FAMILY + 5)]

    family = overlap_families(many, include=lambda f: True, folder_of=folder_of)["families"][0]

    assert family["files"] == FILES_PER_FAMILY + 5
    assert len(family["listed"]) == FILES_PER_FAMILY
    assert len(family["fingerprints"]) == FILES_PER_FAMILY + 5

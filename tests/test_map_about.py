"""The 3D map's "about" answers (plan: "The map as a working tool", slice M3)."""

from backend.services.evidence_graph import EvidenceGraph
from backend.services.map_about import Level, about_item, about_link, about_point, relation_words


def _graph() -> EvidenceGraph:
    nodes = [
        {"id": "app", "label": "app.py", "source_file": "app/app.py", "part": "app"},
        {"id": "run", "label": "run()", "source_file": "app/app.py", "source_location": "L10", "part": "app"},
        {"id": "store", "label": "store.py", "source_file": "lib/store.py", "part": "lib"},
        {"id": "save", "label": "save()", "source_file": "lib/store.py", "source_location": "L4", "part": "lib"},
        {"id": "load", "label": "load()", "source_file": "lib/store.py", "source_location": "L9", "part": "lib"},
        {"id": "test", "label": "test_save()", "source_file": "tests/test_store.py", "part": "tests", "hidden": True},
        {"id": "notes", "label": "Notes", "source_file": "docs/notes.md", "part": "docs"},
    ]
    links = [
        {"source": "app", "target": "run", "relation": "contains"},
        {"source": "store", "target": "save", "relation": "contains"},
        {"source": "store", "target": "load", "relation": "contains"},
        {"source": "run", "target": "save", "relation": "calls", "source_location": "L12"},
        {"source": "run", "target": "load", "relation": "calls", "source_location": "L13"},
        {"source": "app", "target": "store", "relation": "imports", "source_location": "L1"},
        {"source": "save", "target": "run", "relation": "references", "source_location": "L5"},
        {"source": "test", "target": "save", "relation": "calls", "source_location": "L3"},
        {"source": "notes", "target": "save", "relation": "references", "source_location": "L2"},
    ]
    return EvidenceGraph(nodes, links)


def _item(node):
    return {"id": node["id"], "label": node["label"], "path": node["source_file"]}


def _level(include_hidden: bool = False) -> Level:
    return Level(
        group_of=lambda node: node.get("part"),
        labels={"app": "app", "lib": "lib", "tests": "tests", "docs": "docs"},
        visible=lambda node: include_hidden or not node.get("hidden"),
    )


def test_a_link_lists_the_item_links_behind_it_each_way_with_where_they_happen():
    answer = about_link(_graph(), _level(), "app", "lib", _item)

    assert answer["count"] == 4
    forward = answer["a_to_b"]
    assert forward["count"] == 3
    assert forward["relations"][0] == {"relation": "calls", "words": "calls", "count": 2}
    # In file order, each with the line where it happens.
    assert [(e["from"]["label"], e["words"], e["to"]["label"], e["line"]) for e in forward["examples"]] == [
        ("app.py", "imports", "store.py", 1),
        ("run()", "calls", "save()", 12),
        ("run()", "calls", "load()", 13),
    ]
    # A mention from lib back to app is the other way round, and listed after real dependencies.
    assert answer["b_to_a"]["count"] == 1
    assert answer["b_to_a"]["examples"][0]["words"] == "refers to"


def test_a_link_counts_only_items_shown_on_the_map():
    shown = about_link(_graph(), _level(), "tests", "lib", _item)
    assert shown["count"] == 0
    with_hidden = about_link(_graph(), _level(include_hidden=True), "tests", "lib", _item)
    assert with_hidden["count"] == 1


def test_a_point_says_what_it_uses_what_uses_it_and_its_most_used_items():
    answer = about_point(_graph(), _level(), "lib", _item)

    assert [(p["label"], p["count"]) for p in answer["uses"]] == [("app", 1)]
    assert [(p["label"], p["count"]) for p in answer["used_by"]] == [("app", 3), ("docs", 1)]
    assert answer["used_by_total"] == 4
    top = answer["most_used"][0]
    assert (top["label"], top["count"], top["from"]) == ("save()", 2, ["app", "docs"])


def test_an_item_separates_what_it_uses_from_what_holds_it():
    answer = about_item(_graph(), "run", _item)

    assert [o["label"] for o in answer["uses"]] == ["load()", "save()"]
    assert [o["label"] for o in answer["held_by"]] == ["app.py"]
    # What uses it: save() mentions it, at line 5 of save()'s own file.
    assert [(o["label"], o["words"], o["at_line"]) for o in answer["used_by"]] == [("save()", "refers to", 5)]


def test_an_item_lists_code_that_calls_it_before_documents_that_mention_it():
    answer = about_item(_graph(), "save", _item)

    assert [o["label"] for o in answer["used_by"]] == ["run()", "test_save()", "Notes"]
    assert answer["used_by_total"] == 3
    assert {r["relation"]: r["count"] for r in answer["used_by_relations"]} == {"calls": 2, "references": 1}


def test_relations_read_as_plain_words():
    assert relation_words("imports_from") == "imports from"
    assert relation_words("reads_from") == "reads"
    assert relation_words("some_new_kind") == "some new kind"

"""Read an explicitly recorded document trail from private machine state on demand."""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from urllib.parse import quote, unquote, urlencode, urlsplit

from pydantic import BaseModel, Field, HttpUrl, model_validator

from . import business_documents as docs


class Node(BaseModel):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    kind: str
    detail: str
    document: str | None = None
    url: HttpUrl | None = None


class Connection(BaseModel):
    source: str
    target: str
    label: str
    evidence: str
    status: Literal["recorded", "overlap", "proposed", "older"]


class Trail(BaseModel):
    title: str
    checked: str
    nodes: list[Node] = Field(min_length=1, max_length=32)
    edges: list[Connection] = Field(max_length=80)

    @model_validator(mode="after")
    def valid_connections(self):
        ids = {node.id for node in self.nodes}
        if len(ids) != len(self.nodes) or any(e.source not in ids or e.target not in ids for e in self.edges):
            raise ValueError("Trail has duplicate or unknown node IDs")
        return self


class Catalog(BaseModel):
    libraries: dict[str, HttpUrl] = Field(default_factory=dict)
    trails: list[Trail] = Field(default_factory=list)

    @classmethod
    def load(cls, index_file: Path) -> "Catalog":
        try:
            return cls.model_validate_json(index_file.with_name("document-evidence.json").read_bytes())
        except FileNotFoundError:
            return cls()

    def trails_by_document(self) -> dict[str, Trail]:
        by_handle = {}
        for trail in self.trails:
            for node in trail.nodes:
                if node.document:
                    by_handle.setdefault(node.document, trail)
        for trail in self.trails:
            if primary := trail.nodes[0].document:
                by_handle[primary] = trail
        return by_handle


def saved_document_maps(index_file: Path) -> list[dict[str, str]]:
    """List the catalog's primary documents in display order, restricted to the saved listing."""
    titles = {t.nodes[0].document: t.title for t in Catalog.load(index_file).trails if t.nodes[0].document}
    listed = docs.listed_handles(docs.listing_path(index_file), set(titles))
    return [{"handle": handle, "title": title} for handle, title in titles.items() if handle in listed]


def library_link(libraries: dict[str, HttpUrl], handle: str) -> str | None:
    root, _, relative = handle.partition(":")
    library = libraries.get(root)
    if not library or not relative or any(p in ("", ".", "..") for p in relative.split("/")):
        return None
    uri = urlsplit(str(library))
    if (uri.scheme != "https" or not (uri.hostname or "").endswith(".sharepoint.com")
            or uri.username or uri.password or uri.query or uri.fragment or "\\" in relative):
        return None
    folder = unquote(uri.path).rstrip("/")
    item = folder + "/" + relative
    personal = uri.hostname.endswith("-my.sharepoint.com") and folder.startswith("/personal/")
    if personal and relative.lower().endswith(".docx"):
        # My files may return to the directory after an account signs in.
        return f"https://{uri.netloc}/:w:/r{quote(item)}?web=1"
    query = urlencode({"id": item, "parent": item.rsplit("/", 1)[0]}, quote_via=quote)
    viewer = "/my" if personal else f"{quote(folder)}/Forms/AllItems.aspx"
    return f"https://{uri.netloc}{viewer}?{query}"


def document_map(index_file: Path, handle: str) -> dict | None:
    listing = docs.listing_path(index_file)
    if not docs.listed_handles(listing, {handle}):
        return None
    catalog = Catalog.load(index_file)
    # A handover may be cited in another trail. Its own trail takes precedence.
    primary = {t.nodes[0].document: t for t in catalog.trails if t.nodes[0].document}
    trail = catalog.trails_by_document().get(handle)
    if trail is None:
        title = handle.rsplit(":", 1)[-1].rsplit("/", 1)[-1]
        trail = Trail(title=title, checked="", nodes=[
            Node(id="document", title=title, kind="Document", detail="From the saved document listing.", document=handle)
        ], edges=[])
    listed = docs.listed_handles(listing, {n.document for n in trail.nodes if n.document})
    nodes = []
    for n in trail.nodes:
        url = None
        if n.document in listed:
            url = library_link(catalog.libraries, n.document)
        elif n.document is None and n.url and n.url.scheme == "https" and not n.url.username and not n.url.password:
            url = str(n.url)
        related = n.document in listed and n.document in primary and primary[n.document] is not trail
        nodes.append({**n.model_dump(exclude={"url"}), "url": url, "listed": n.document in listed,
                      "has_related_map": related})
    return {"title": trail.title, "checked": trail.checked, "nodes": nodes, "edges": trail.edges,
            "focus": next(n.id for n in trail.nodes if n.document == handle)}

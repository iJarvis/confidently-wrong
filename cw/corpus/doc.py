"""One generated document, and the writer that puts numbers into it.

A document's numbers go in only through Writer.n(), which calls a Facts method, formats the value and records a
claim: the method, its arguments, the value and the exact text. The checker recomputes every claim and finds its
text in the body. Tags (stale, superseded, buried, noise and so on) stay in the manifest and never reach the index,
so the analyst sees a stale document exactly as the company left it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

import yaml

FORMATS = {
    "int": lambda v: f"{v:,}",
    "pct0": lambda v: f"{v * 100:.0f}%",
    "pct1": lambda v: f"{v * 100:.1f}%",
    "spct0": lambda v: f"{'+' if v >= 0 else '−'}{abs(v) * 100:.0f}%",
    "spct1": lambda v: f"{'+' if v >= 0 else '−'}{abs(v) * 100:.1f}%",
    "usd0": lambda v: f"${v:,.0f}",
    "usd2": lambda v: f"${v:,.2f}",
}


def jsonable(v):
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    return v


@dataclass
class Doc:
    id: str
    path: str
    title: str
    date: date
    author: str
    kind: str
    topics: list[str]
    body: str = ""
    status: str = "current"
    entities: list[str] = field(default_factory=list)
    access: list[str] = field(default_factory=lambda: ["all_staff"])
    superseded_by: str | None = None
    tags: list[str] = field(default_factory=list)
    claims: list[dict] = field(default_factory=list)

    def front_matter(self) -> dict:
        meta = {"id": self.id, "title": self.title, "date": self.date.isoformat(), "author": self.author,
                "status": self.status, "topics": self.topics, "entities": self.entities, "access": self.access}
        if self.superseded_by:
            meta["superseded_by"] = self.superseded_by
        return meta

    def text(self) -> str:
        return "---\n" + yaml.safe_dump(self.front_matter(), sort_keys=False, width=110) + "---\n\n" + self.body.strip() + "\n"

    def manifest(self) -> dict:
        return {"id": self.id, "path": self.path, "kind": self.kind, "date": self.date.isoformat(), "status": self.status,
                "tags": self.tags, "chars": len(self.body), "claims": self.claims}


class Writer:
    """Collects the claims for one document while its body is being written."""

    def __init__(self, facts, doc_date: date):
        self.facts = facts
        self.date = doc_date
        self.claims: list[dict] = []

    def n(self, method: str, fmt: str, /, **args) -> str:
        value = getattr(self.facts, method)(**args)
        if value is None:
            raise ValueError(f"{method}{args} has no value")
        text = FORMATS[fmt](value)
        self.claims.append({"method": method, "args": jsonable(args), "value": value, "fmt": fmt, "text": text})
        return text

    def v(self, method: str, /, **args):
        """The value without stating it, for wording choices like 'up' or 'down'. Not a claim."""
        return getattr(self.facts, method)(**args)

    def const(self, name: str, value, fmt: str) -> str:
        return self.n("const", fmt, name=name, value=value)

    def done(self, doc: Doc, body: str) -> Doc:
        doc.body = re.sub(r"\n{3,}", "\n\n", body.strip()) + "\n"
        doc.claims = self.claims
        return doc


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

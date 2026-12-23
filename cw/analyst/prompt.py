"""Render the system prompt file for a layer, context strategy and persona.

Every condition gets the same base prompt and a compact table list. "none" stops there.
"everything" adds every item the persona may see, label and summary, with no budget.
One file per (layer, strategy, persona), so Claude Code's prompt caching can reuse it.

The strategies that choose context per question (search, picks, lookup) use render_chosen(): the same base prompt
and table list, then the packed items, the menu, or for lookup only the topic list. Its file is named by its content.
"""

from __future__ import annotations

import datetime as dt
import os
import threading
from pathlib import Path

import duckdb
import yaml

from cw.analyst import index
from cw.analyst.layers import world_db
from cw.generator import config as C

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build" / "prompts"
TYPE_ORDER = ["metric", "model", "source", "issue", "event", "doc", "analysis", "owner"]
TYPE_HEADINGS = {"metric": "Metrics", "model": "Models (tables)", "source": "Source tables", "issue": "Known data issues",
                 "event": "Business events", "doc": "Company documents", "analysis": "Past analyses", "owner": "Owners"}


def personas() -> dict[str, dict]:
    return yaml.safe_load((ROOT / "context" / "personas.yml").read_text())["personas"]


def permitted(layer: str, persona: str, size: str = index.SIZE) -> list[dict]:
    roles = set(personas()[persona]["roles"])
    return [i for i in index.load(layer, size) if roles & set(i["access"])]


def compact_schema(layer: str, world: str = "v1") -> str:
    con = duckdb.connect(str(world_db(layer, world)), read_only=True)
    rows = con.execute(
        "select table_schema || '.' || table_name, string_agg(column_name || ' ' || lower(data_type), ', ' order by ordinal_position) "
        "from information_schema.columns where table_schema not in ('information_schema', 'pg_catalog') group by 1 order by 1"
    ).fetchall()
    con.close()
    return "\n".join(f"- {t}({cols})" for t, cols in rows)


def _day(d: dt.date) -> str:
    return f"{d:%A} {d.day} {d:%B %Y}"


PROMPTS = {"v1": "answer_system.md", "v2": "answer_system_v2.md"}  # v2 adds the ask rule (23 Dec)


def base(layer: str, persona: str, version: str, world: str, tools_note: str = "") -> list[str]:
    template = (ROOT / "prompts" / PROMPTS[version]).read_text()
    text = template.format(persona=personas()[persona]['asker'], today=_day(C.AS_OF),
                           data_end=_day(C.END), tools_note=tools_note)
    return [text.strip(), "## Warehouse tables\n\n" + compact_schema(layer, world)]


def render(layer: str, strategy: str, persona: str, version: str = "v1", *, size: str = index.SIZE,
           world: str = "v1") -> tuple[Path, list[str]]:
    """Write the prompt file. Returns its path and the ids of the context items it carries."""
    parts = base(layer, persona, version, world)
    ids: list[str] = []
    if strategy == "everything":
        items = [i for i in permitted(layer, persona, size) if i["type"] in TYPE_ORDER]
        parts.append("## Company context\n\nEverything the company has written down about its data: the metric catalog, "
                     "table documentation, the known-issue register, business events, documents and past analyses.")
        for t in TYPE_ORDER:
            group = [i for i in items if i["type"] == t]
            if not group:
                continue
            blocks = [f'<context id="{i["id"]}" type="{i["type"]}">\n{i["label"]}\n{i.get("body") or i["summary"]}\n</context>'
                      for i in group]
            parts.append(f"### {TYPE_HEADINGS[t]}\n\n" + "\n\n".join(blocks))
            ids += [i["id"] for i in group]
    elif strategy != "none":
        raise ValueError(f"strategy {strategy} chooses per question: use render_chosen()")
    OUT.mkdir(parents=True, exist_ok=True)
    prefix = "" if (world, size) == ("v1", index.SIZE) else f"{world}-{size}-"
    path = OUT / f"{prefix}{layer}-{strategy}-{persona}{'' if version == 'v1' else '-' + version}.md"
    _write(path, "\n\n".join(parts) + "\n")
    return path, ids


TOOLS_NOTE = {
    "search": " You can also read more of the company's written context with fetch_context, by item id.",
    "picks": " You can also read more of the company's written context with fetch_context, by item id.",
    "lookup": (" You can also search the company's written context with search_context and read any item in full "
               "with fetch_context."),
}


def render_chosen(layer: str, strategy: str, persona: str, version: str = "v1", *, world: str, packed: list[dict],
                  menu: list[dict], topics: list[dict] | None = None) -> Path:
    """The prompt for a strategy that chose its context for this question. `packed` and `menu` are index items."""
    parts = base(layer, persona, version, world, TOOLS_NOTE[strategy])
    if strategy == "lookup":
        parts.append("## Company context\n\nNothing from the company's written context is included up front. "
                     "It covers these topics:\n\n" + "\n".join(f"- {t['id']}: {t['label']}" for t in topics or []))
    else:
        parts.append("## Company context\n\nThe items chosen for this question from everything the company has "
                     "written down about its data: metric definitions, table documentation, known issues, business "
                     "events, documents and past analyses.")
        for t in TYPE_ORDER + ["topic"]:
            group = [i for i in packed if i["type"] == t]
            if group:
                heading = TYPE_HEADINGS.get(t, "Topics")
                parts.append(f"### {heading}\n\n" + "\n\n".join(
                    f'<context id="{i["id"]}" type="{i["type"]}">\n{i["label"]}\n{i.get("body") or i["summary"]}\n</context>'
                    for i in group))
        if menu:
            parts.append("### More items you can fetch\n\nThese also matched but didn't fit. Read any of them with "
                         "fetch_context.\n\n" + "\n".join(f"- {i['id']}: {i['label']}" for i in menu))
    text = "\n\n".join(parts) + "\n"
    path = OUT / "chosen" / f"{index.sha(text).removeprefix('sha256:')}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    _write(path, text)
    return path


def _write(path: Path, text: str) -> None:
    # Runs render in parallel threads, and Claude Code reads this file at start-up. Write a temp file and
    # rename it over the old one, so no reader ever sees a half-written prompt.
    if not path.exists() or path.read_text() != text:
        tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(text)
        os.replace(tmp, path)


if __name__ == "__main__":
    for layer, strategy in [("raw", "none"), ("modeled", "everything")]:
        for p in personas():
            path, ids = render(layer, strategy, p)
            print(f"{path.relative_to(ROOT)}: {len(ids)} items, {index.tokens(path.read_text()):,} tokens (est.)")

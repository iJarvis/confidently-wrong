"""Choose the context for one question under one strategy (docs/13, section 5).

  none        nothing: the table list only
  everything  every item in the prompt (prompt.render, no choosing)
  search      the question goes through search; the top items are packed, the rest of them become the menu
  picks       Haiku reads every item's one-line label and picks up to picks_max ids, which are packed the same way
  lookup      nothing packed: a topic list, and the analyst searches and fetches with tools

Settings are in config/context.yml. code_hash() changes when they or this code change, and it is part of every
cache key for these strategies, so a cached answer from other settings is never replayed.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

import yaml

from cw.analyst import claude, embed, pack, prompt, search
from cw.generator import config as C

ROOT = Path(__file__).resolve().parents[2]
CFG = yaml.safe_load((ROOT / "config" / "context.yml").read_text())
CHOOSING = ("search", "picks", "lookup")
STRATEGIES = ("none", "everything", *CHOOSING)
TOOLS = {"none": ["run_sql"], "everything": ["run_sql"], "search": ["run_sql", "fetch_context"],
         "picks": ["run_sql", "fetch_context"], "lookup": ["run_sql", "search_context", "fetch_context"]}
PICKS_SCHEMA = json.dumps({"type": "object", "additionalProperties": False, "required": ["ids"],
                           "properties": {"ids": {"type": "array", "items": {"type": "string"}}}})
CODE = ["config/context.yml", "prompts/picker_system.md", "cw/analyst/route.py", "cw/analyst/pack.py",
        "cw/analyst/search.py", "cw/analyst/embed.py", "cw/analyst/mcp_server.py", "cw/analyst/tools.py"]


def code_hash() -> str:
    h = hashlib.sha256()
    for p in CODE:
        h.update(p.encode() + b"\n" + (ROOT / p).read_bytes())
    return h.hexdigest()[:16]


def picker_prompt(layer: str, size: str, world: str, persona: str, items: list[dict]) -> Path:
    text = (ROOT / "prompts" / "picker_system.md").read_text().format(
        today=prompt._day(C.AS_OF), data_end=prompt._day(C.END), max=CFG["picks_max"],
        items="\n".join(pack.menu_line(i) for i in items))
    path = prompt.OUT / f"picker-{world}-{size}-{layer}-{persona}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    prompt._write(path, text)
    return path


def pick(question: str, layer: str, size: str, world: str, persona: str, items: list[dict], cfg: dict = CFG) -> dict:
    """Haiku's picks, through the same cached `claude -p` wrapper as every other call."""
    m = cfg["picker"]
    path = picker_prompt(layer, size, world, persona, items)
    key = {"model": m["model"], "effort": m["effort"], "system": hashlib.sha256(path.read_bytes()).hexdigest(),
           "schema": PICKS_SCHEMA, "max": cfg["picks_max"]}
    args = ["--model", m["model"], "--effort", m["effort"], "--system-prompt-file", str(path), "--tools", "",
            "--json-schema", PICKS_SCHEMA, "--setting-sources", "project", "--output-format", "json"]
    with tempfile.TemporaryDirectory(prefix="cw-pick-") as tmp:
        res = claude.call(args=args, prompt=question, cwd=Path(tmp), key_parts=key,
                          timeout_s=claude.CONFIG["limits"]["run_timeout_s"], tag="route")
    result = res["result"] or {}
    out = claude.structured(result) or {}
    raw = [str(i) for i in out.get("ids", [])] if isinstance(out.get("ids"), list) else []
    known = {i["id"] for i in items}
    ids = [i for i in dict.fromkeys(raw) if i in known][: cfg["picks_max"]]
    error = "timeout" if res["timed_out"] else (None if out else "no structured picks")
    return {"ids": ids, "returned": len(raw), "unknown": [i for i in raw if i not in known], "error": error,
            "model": m["model"], "effort": m["effort"], "usage": claude.usage_of(result),
            "cost_usd": round(result.get("total_cost_usd") or 0, 4), "latency_ms": res["latency_ms"],
            "cached": bool(res.get("cached"))}


def choose(question: str, *, layer: str, size: str, world: str, persona: str, strategy: str, items: list[dict],
           cfg: dict = CFG) -> dict:
    """The ranked ids a strategy chooses, before packing."""
    by_id = {i["id"]: i for i in items}
    collapse = bool(cfg.get("collapse_duplicates"))
    out: dict = {"candidates": [], "cost_usd": 0.0, "latency_ms": 0, "error": None}
    if strategy == "search":
        # Collapsing frees slots, so search further and keep the first search_candidates distinct items.
        k, mode = cfg["search_candidates"], cfg.get("search_mode", "lexical")
        vectors = embed.load(layer, size) if mode != "lexical" else None
        hits = search.find(question, k * 5 if collapse else k, set(by_id), mode, search.load(layer, size), vectors)
        if collapse:
            keep = set(pack.collapse([i for i, _ in hits], by_id))
            out["collapsed"] = [i for i, _ in hits if i not in keep]
            hits = [h for h in hits if h[0] in keep][:k]
        out["candidates"] = [i for i, _ in hits]
        out["scores"] = {i: s for i, s in hits}
        return out
    elif strategy == "picks":
        p = pick(question, layer, size, world, persona, items, cfg)
        out["candidates"] = p.pop("ids")
        out["picks"] = p
        out |= {"cost_usd": p["cost_usd"], "latency_ms": p["latency_ms"], "error": p["error"]}
    if collapse:
        kept = pack.collapse(out["candidates"], by_id)
        out["collapsed"] = [i for i in out["candidates"] if i not in kept]
        out["candidates"] = kept
    return out


def fit(candidates: list[str], by_id: dict[str, dict], cfg: dict = CFG) -> dict:
    return pack.pack(candidates, by_id, budget=cfg["budget_tokens"], menu_budget=cfg["menu_tokens"],
                     chars_per_token=cfg["chars_per_token"])


def route(question: str, *, layer: str, size: str, world: str, persona: str, strategy: str) -> dict:
    """Returns what was chosen, packed and put on the menu, as the trace's `route`."""
    assert strategy in CHOOSING, strategy
    items = prompt.permitted(layer, persona, size)
    by_id = {i["id"]: i for i in items}
    out: dict = {"decision": strategy, "permitted": len(items), "candidates": [], "packed": [], "menu": [],
                 "dropped": [], "tokens_packed": 0, "tokens_menu": 0, "cost_usd": 0.0, "latency_ms": 0, "error": None}
    if strategy != "lookup":
        out |= choose(question, layer=layer, size=size, world=world, persona=persona, strategy=strategy, items=items)
        out |= fit(out["candidates"], by_id)
    packed = [by_id[p["id"]] for p in out["packed"]]
    menu = [by_id[i] for i in out["menu"]]
    topics = [i for i in items if i["type"] == "topic"] if strategy == "lookup" else None
    out["system_prompt"] = prompt.render_chosen(layer, strategy, persona, world=world, packed=packed, menu=menu,
                                                topics=topics)
    return out


def recall(required: list[str], packed: list[str], menu: list[str], tool_calls: list[dict]) -> dict:
    """How much of what the question needs reached the model. Reached: packed into the prompt, or fetched in full.
    Shown: reached, or at least listed by id and label (the menu, or a search result)."""
    fetched = [c["id"] for c in tool_calls if c.get("tool") == "fetch_context" and not c.get("error")]
    listed = [i for c in tool_calls if c.get("tool") == "search_context" for i in c.get("results") or []]
    reached = set(packed) | set(fetched)
    shown = reached | set(menu) | set(listed)
    need = list(dict.fromkeys(required))
    return {"required": need, "reached": [i for i in need if i in reached], "shown": [i for i in need if i in shown],
            "fetched": list(dict.fromkeys(fetched)), "searches": sum(1 for c in tool_calls if c.get("tool") == "search_context"),
            "recall": round(sum(i in reached for i in need) / len(need), 4) if need else None,
            "recall_shown": round(sum(i in shown for i in need) / len(need), 4) if need else None}

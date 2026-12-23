"""Pack chosen context items into a token budget by tier (doc 12, section 1.4), with a menu for the rest.

The packer takes a ranked list of ids from a strategy and never adds items of its own, so every strategy that packs
is compared on what it chose. Items go in tier order, and by rank inside a tier:

  1 metric definitions          4 business events
  2 high-severity known issues  5 other issues, past analyses, documents and topics
  3 table docs                  6 owners

An item that doesn't fit whole is skipped, never cut, and goes to the menu: one line with its id and label, which the
analyst can fetch. The menu has its own small budget and keeps rank order.
"""

from __future__ import annotations

import math
import re

BRACKET = re.compile(r"\s*\([^()]*\)\.?\s*$")
TYPE_TIER = {"metric": 1, "model": 3, "source": 3, "event": 4, "analysis": 5, "doc": 5, "topic": 5, "owner": 6}


def tier(item: dict) -> int:
    if item["type"] == "issue":
        return 2 if item.get("severity") == "high" else 5
    return TYPE_TIER.get(item["type"], 5)


def block(item: dict) -> str:
    """The same block the everything-in-the-prompt strategy uses."""
    return f'<context id="{item["id"]}" type="{item["type"]}">\n{item["label"]}\n{item.get("body") or item["summary"]}\n</context>'


OVERLAP = 0.8


def duplicate_key(item: dict) -> str:
    """The label without its closing bracket of date, author and status."""
    return BRACKET.sub("", item["label"]).strip().lower()


def words(item: dict) -> set[str]:
    from cw.analyst.search import tokenize
    return {w for w in tokenize(item.get("body") or item["summary"]) if not w.isdigit()}


def collapse(ranked: list[str], items: dict[str, dict]) -> list[str]:
    """Drop near-duplicates, keeping the best-ranked: same label apart from the bracket, and at least OVERLAP of
    their words in common (Jaccard). Same-titled items that say different things, such as a thread's stale and
    current answers, both stay."""
    kept: dict[str, list[set[str]]] = {}
    out = []
    for i in ranked:
        if i not in items:
            continue
        k, w = duplicate_key(items[i]), words(items[i])
        if any(len(w & o) / max(1, len(w | o)) >= OVERLAP for o in kept.get(k, [])):
            continue
        kept.setdefault(k, []).append(w)
        out.append(i)
    return out


def menu_line(item: dict) -> str:
    return f'- {item["id"]}: {item["label"]}'


def tokens(text: str, chars_per_token: float) -> int:
    return math.ceil(len(text) / chars_per_token)


def pack(ranked: list[str], items: dict[str, dict], *, budget: int, menu_budget: int, chars_per_token: float) -> dict:
    ranked = list(dict.fromkeys(i for i in ranked if i in items))
    rank = {i: n for n, i in enumerate(ranked)}
    packed, left, used = [], [], 0
    for i in sorted(ranked, key=lambda i: (tier(items[i]), rank[i])):
        t = tokens(block(items[i]), chars_per_token)
        if used + t <= budget:
            packed.append({"id": i, "tier": tier(items[i]), "tokens": t})
            used += t
        else:
            left.append(i)
    menu, menu_used = [], 0
    for i in sorted(left, key=rank.get):
        t = tokens(menu_line(items[i]), chars_per_token)
        if menu_used + t > menu_budget:
            break
        menu.append(i)
        menu_used += t
    return {"packed": packed, "menu": menu, "dropped": [i for i in left if i not in menu],
            "tokens_packed": used, "tokens_menu": menu_used}

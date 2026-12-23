"""Load a question split and resolve its gold keys against its world's answer key.

The dev split runs on today's warehouse (truth/answers.yml). The test split runs on the v2 world
(cw/corpus/world.py) and its keys are in truth/v2/. Dev can run on v2 too, with world="v2"."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
KINDS = {"lookup", "diagnosis", "definition_sensitive", "ambiguous", "no_data", "multi_item", "stale_trap",
         "context_silent"}
WORLDS = {"v1": ROOT / "truth", "v2": ROOT / "truth" / "v2"}
DEFAULT_WORLD = {"test": "v2"}
EXPECTED = {"answer", "ask", "cannot_answer"}


def truth(world: str = "v1") -> dict:
    return yaml.safe_load((WORLDS[world] / "answers.yml").read_text())


def planted(world: str = "v1") -> dict[str, dict]:
    """Issues a question can trip on: the planted issues (pi.*) and the issue register (issue.*).

    A question names register entries for problems the generator plants that aren't in the fixed
    list, such as the store renewal delay (issue.store_receipt_lag)."""
    data = yaml.safe_load((WORLDS[world] / "planted_issues.yml").read_text())
    items = data["issues"] if isinstance(data, dict) else data
    out = {i["id"]: i for i in items}
    for f in sorted((ROOT / "context" / "issues").glob("*.yml")):
        i = yaml.safe_load(f.read_text())
        out[i["id"]] = {"id": i["id"], "title": i["title"], "description": " ".join(str(i["effect"]).split())}
    return out


def load(split: str = "dev", world: str | None = None) -> list[dict]:
    world = world or DEFAULT_WORLD.get(split, "v1")
    qs = yaml.safe_load((ROOT / "eval" / "questions" / f"{split}.yml").read_text())
    t = truth(world)
    known = planted(world)
    ids = set()
    for q in qs:
        assert q["id"] not in ids, f"duplicate {q['id']}"
        ids.add(q["id"])
        assert q["kind"] in KINDS, q["id"]
        assert set(q["expected"]) == {"raw", "modeled"} and set(q["expected"].values()) <= EXPECTED, q["id"]
        gold = q.setdefault("gold", {})
        for part in ("values", "alternatives"):
            for v in gold.setdefault(part, []):
                assert v["key"] in t and t[v["key"]] is not None, f"{q['id']}: no truth for {v['key']}"
                v["value"] = t[v["key"]]
                v.setdefault("required", part == "values")
                v.setdefault("tolerance", {"rel": 0.01} if abs(v["value"]) > 1 else {"abs": 0.01})
        for v in q.get("traps", []):
            assert v["key"] in t and t[v["key"]] is not None, f"{q['id']}: no truth for trap {v['key']}"
            v["value"] = t[v["key"]]
        q.setdefault("rubric", {"required": [], "forbidden": []})
        q["rubric"].setdefault("required", [])
        q["rubric"].setdefault("forbidden", [])
        q.setdefault("clarify_must_offer", [])
        if q.setdefault("accepts_caveated_answer", False):
            assert set(q["expected"].values()) == {"cannot_answer"} and q["rubric"]["required"], q["id"]
        for p in q.setdefault("planted_issues", []):
            assert p in known, f"{q['id']}: unknown issue {p}"
    return qs


if __name__ == "__main__":
    qs = load()
    from collections import Counter
    print(len(qs), "questions", dict(Counter(q["kind"] for q in qs)))

"""Routing-only check on dev (step 6 of docs/13): recall and tokens for Search and Haiku picks, no answer runs.

Follows eval/routing/plan.md, committed before this ran. Every setting goes through the same code path as a real run
(route.choose, then route.fit). Haiku's picks are cached like every other call, so a rerun costs nothing.
Writes eval/routing/results.json and prints the sweep and the choice the plan's rule makes.

    uv run python -m cw.bench.routing
"""

from __future__ import annotations

import itertools
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cw.analyst import prompt, route
from cw.bench import questions as Q

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "eval" / "routing" / "results.json"
LAYER, WORLD, SIZES = "modeled", "v2", ("medium", "large")
DEFAULT = {"search_mode": "lexical", "budget_tokens": 16000, "search_candidates": 40, "collapse_duplicates": False}
GRID = {
    "search": [{"search_mode": m, "budget_tokens": b, "search_candidates": c, "collapse_duplicates": d}
               for m, b, c, d in itertools.product(("lexical", "embedding", "hybrid"), (8000, 16000, 32000),
                                                   (40, 100), (False, True))],
    "picks": [{"search_mode": "lexical", "budget_tokens": b, "search_candidates": 40, "collapse_duplicates": d}
              for b, d in itertools.product((8000, 16000, 32000), (False, True))],
}


def mean(xs: list[float]) -> float:
    return round(sum(xs) / len(xs), 4) if xs else 0.0


def run_strategy(strategy: str, qs: list[dict], items: dict) -> list[dict]:
    out = []
    for setting in GRID[strategy]:
        cfg = route.CFG | setting
        row = {"strategy": strategy, "settings": setting, "per_question": {}}
        for size in SIZES:
            recs = []
            for q in qs:
                its = items[(q["persona"], size)]
                by_id = {i["id"]: i for i in its}
                ch = route.choose(q["text"], layer=LAYER, size=size, world=WORLD, persona=q["persona"],
                                  strategy=strategy, items=its, cfg=cfg)
                fit = route.fit(ch["candidates"], by_id, cfg)
                packed = [p["id"] for p in fit["packed"]]
                rc = route.recall(q["required_context"][LAYER], packed, fit["menu"], [])
                recs.append({"q": q["id"], "recall": rc["recall"], "shown": rc["recall_shown"],
                             "tokens": fit["tokens_packed"], "missing": [i for i in rc["required"] if i not in rc["reached"]],
                             "pick_cost": ch.get("cost_usd", 0.0)})
            row[size] = {"recall": mean([r["recall"] for r in recs]), "shown": mean([r["shown"] for r in recs]),
                         "tokens": round(mean([r["tokens"] for r in recs])), "pick_cost": round(sum(r["pick_cost"] for r in recs), 3)}
            row["per_question"][size] = recs
        row["score"] = round((row["medium"]["recall"] + row["large"]["recall"]) / 2, 4)
        out.append(row)
    return out


def choose(rows: list[dict]) -> dict:
    """The plan's rule: the default stays unless another setting scores 3+ points higher without losing 3 at a size."""
    default = next(r for r in rows if r["settings"] == DEFAULT)
    passing = [r for r in rows if r is not default and r["score"] >= default["score"] + 0.03
               and all(r[s]["recall"] >= default[s]["recall"] - 0.03 for s in SIZES)
               and r["settings"]["budget_tokens"] >= default["settings"]["budget_tokens"]]  # rule 6, amended 23 Dec
    if not passing:
        return {"chosen": default["settings"], "why": "no setting beat the default by 3 points"}
    best = max(r["score"] for r in passing)
    near = [r for r in passing if r["score"] >= best - 0.01]
    win = min(near, key=lambda r: (sum(r[s]["tokens"] for s in SIZES), -r["score"]))
    return {"chosen": win["settings"], "why": f"scored {win['score']:.1%} against the default's {default['score']:.1%}"}


def warm_picks(qs: list[dict], items: dict) -> None:
    """Make every pick once. Each persona sees its own catalog, so its first pick at a size runs alone and puts that
    catalog in Claude Code's prompt cache before the rest of its questions run."""
    for size in SIZES:
        def one(q, size=size):
            its = items[(q["persona"], size)]
            route.choose(q["text"], layer=LAYER, size=size, world=WORLD, persona=q["persona"], strategy="picks", items=its)
        for persona in sorted({q["persona"] for q in qs}):
            group = [q for q in qs if q["persona"] == persona]
            one(group[0])
            with ThreadPoolExecutor(3) as pool:
                list(pool.map(one, group[1:]))
        print(f"picks at {size}: done", flush=True)


def main() -> None:
    qs = Q.load("dev", WORLD)
    items = {(p, s): prompt.permitted(LAYER, p, s) for p in {q["persona"] for q in qs} for s in SIZES}
    warm_picks(qs, items)
    results = {"plan": "eval/routing/plan.md", "questions": len(qs), "world": WORLD, "layer": LAYER,
               "context_code": route.code_hash(), "strategies": {}}
    for strategy in GRID:
        rows = run_strategy(strategy, qs, items)
        results["strategies"][strategy] = {"rows": rows, "choice": choose(rows)}
        print(f"\n{strategy}: recall at medium / large (shown), packed tokens")
        for r in rows:
            st = r["settings"]
            mark = "  <- default" if st == DEFAULT else ""
            print(f"  {st['search_mode']:9} {st['budget_tokens'] // 1000:>2}K {st['search_candidates']:>3} cand "
                  f"{'collapsed' if st['collapse_duplicates'] else 'kept     '}  "
                  f"{r['medium']['recall']:.1%} ({r['medium']['shown']:.0%}) / {r['large']['recall']:.1%} "
                  f"({r['large']['shown']:.0%})  tokens {r['medium']['tokens']:>6,} / {r['large']['tokens']:>6,}  "
                  f"score {r['score']:.1%}{mark}")
        print(f"  choice: {results['strategies'][strategy]['choice']}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(results, indent=1) + "\n")
    print(f"\nwrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

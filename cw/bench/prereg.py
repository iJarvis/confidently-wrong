"""The pre-registered analysis of the test set. Reads eval/prereg.yml, written before any test run.

  python -m cw.bench.prereg              # after grading both tags; writes eval/test/analysis.json
  python -m cw.bench.prereg --partial    # checks the runs so far; reports no outcome

Every figure uses run 1 of each question. Runs 2 and 3 are read only by the agreement check. A comparison
[x, y] in the plan is x minus y. Statistics come from stats.py: a paired bootstrap clustered by question.

Added after the runs started and before any was graded: H2 again, on the questions whose required items all exist
at small size ("H2_same_facts"). The buried documents exist only at medium and large, so H2's baseline, everything
at small size, can't see what the other questions need. The planned H2 is reported unchanged.
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import yaml

from cw.bench import questions as Q
from cw.bench import stats as ST
from cw.bench.screen import binom_upper, p95

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / "eval" / "prereg.yml"
OUT = ROOT / "eval" / "test" / "analysis.json"
CHOOSING = ("search", "lookup", "picks")
FLAG_ERRORS = 3  # prereg.md: a cell with more failed runs than this is flagged
WORKERS = 6


def plan() -> dict:
    return yaml.safe_load(PLAN.read_text())


def load(p: dict, name: str) -> dict[str, list[dict]]:
    """Cell id to its runs, all repeats, from runs.jsonl or graded.jsonl."""
    by_tag = {}
    for m in p["models"].values():
        f = ROOT / "eval" / "results" / m["tag"] / name
        by_tag[m["tag"]] = [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []
    return {c["id"]: [r for r in by_tag[p["models"][c["model"]]["tag"]] if ST.condition(r) == c["condition"]]
            for c in p["cells"]}


def check(p: dict, cells: dict[str, list[dict]], qids: list[str]) -> list[str]:
    """Every way the runs differ from the plan: missing or extra runs, or another model, version, data or setting."""
    out, rep = [], p["repeat_check"]
    version = "claude-code@" + p["harness"].split()[0]
    for c in p["cells"]:
        m, runs = p["models"][c["model"]], cells[c["id"]]
        want = {(q, 1) for q in qids}
        if c["id"] in rep["cells"]:
            want |= {(q, n) for q in rep["questions"] for n in (2, 3)}
        got = Counter((r["question_id"], r["repeat"]) for r in runs)
        for what, n in (("missing", len(want - set(got))), ("not in the plan", len(set(got) - want)),
                        ("duplicated", sum(v > 1 for v in got.values()))):
            if n:
                out.append(f"{c['id']}: {n} runs {what}")
        for r in runs:
            k, size = r["config"], r["condition"]["size"]
            for field, have, need in (("model", k["answer_model"], m["model"]), ("effort", k["effort"], m["effort"]),
                                      ("prompt", k["prompt"], p["prompt"]), ("version", k["harness"], version),
                                      ("world", r["condition"]["world"], p["world"]),
                                      ("data", k["data_hash"], p["frozen"]["data_hash"][size]),
                                      ("context code", k.get("context_code"), p["frozen"]["context_code"])):
                if have != need:
                    out.append(f"{r['run_id']}: {field} is {have}, the plan says {need}")
    return out


def first(runs: list[dict]) -> list[dict]:
    return [r for r in runs if r["repeat"] == 1]


def scored(runs: list[dict]) -> list[dict]:
    return [r for r in runs if r["grade"]["outcome"] != "error"]


def usable(r: dict) -> bool:
    return r["grade"]["outcome"] in ST.GOOD


def wrong(r: dict) -> bool:
    return r["grade"]["outcome"] == "confidently_wrong"


def cost(r: dict) -> float:
    return (r["cost_usd"]["api_equivalent"] or 0) + (r["cost_usd"].get("routing") or 0)


def mean(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def share(rs: list[dict], f) -> dict:
    return {"n": len(rs), "k": sum(map(f, rs)), "rate": sum(map(f, rs)) / len(rs) if rs else None}


def tokens_in(r: dict) -> int:
    u = r.get("usage") or {}
    return u.get("input", 0) + u.get("cache_write", 0) + u.get("cache_read", 0)


def health(runs: list[dict]) -> dict:
    """What a cell looks like without its grades."""
    t = [r["latency_ms"]["total"] / 1000 for r in runs]
    failed = {r["run_id"]: r["error"] for r in runs if r["error"]}
    return {"runs": len(runs), "failed": failed, "flagged": len(failed) > FLAG_ERRORS,
            "cost": sum(map(cost, runs)), "routing_cost": sum(r["cost_usd"].get("routing") or 0 for r in runs),
            "recall": mean(r["context"]["recall"] for r in runs),
            "recall_shown": mean(r["context"]["recall_shown"] for r in runs),
            "prompt_tokens": mean(r["route"]["tokens_prompt"] for r in runs), "input_tokens": mean(map(tokens_in, runs)),
            "median_s": statistics.median(t) if t else None, "p95_s": p95(t) if t else None,
            "sql_calls": mean(r["sql_calls"] for r in runs),
            "context_calls": mean(sum(c["tool"] in ("search_context", "fetch_context") for c in r["tool_calls"])
                                  for r in runs)}


def profile(runs: list[dict]) -> dict:
    s, h = scored(runs), health(runs)
    u = share(s, usable)
    failed = {r["run_id"]: r["error"] or r["grade"].get("reason") for r in runs if r["grade"]["outcome"] == "error"}
    return h | {"failed": failed, "flagged": len(failed) > FLAG_ERRORS, "usable": u,
                "confidently_wrong": share(s, wrong), "outcomes": dict(Counter(r["grade"]["outcome"] for r in runs)),
                "cost_per_usable": h["cost"] / u["k"] if u["k"] else None}


def exact(x: list[dict], y: list[dict], f, higher: bool, margin: float) -> dict:
    """Exact upper bound on the share of questions where x does worse than y. Only questions graded in both cells
    count: with one run each, a failed run leaves nothing to compare."""
    a, b = ({r["question_id"]: f(r) for r in scored(s)} for s in (x, y))
    both = sorted(set(a) & set(b))
    worse = [q for q in both if a[q] != b[q] and a[q] != higher]
    better = [q for q in both if a[q] != b[q] and a[q] == higher]
    bound = binom_upper(len(worse), len(both)) if both else None
    return {"questions": len(both), "worse": worse, "better": better, "worse_share_upper": bound,
            "wider_than_margin": bound is None or bound > margin}


def decide(kind: str, m: dict, margins: tuple[float, float]) -> str:
    """The plan's rule for one comparison. Effects are x minus y, rates as fractions."""
    u, w, c = m["right"], m["confidently_wrong"], m["cost_per_right"]
    if kind == "H3":
        return "clear" if u["lo"] > 0 or u["hi"] < 0 else "inconclusive"
    ok = u["lo"] > -margins[0] and w["hi"] < margins[1]
    if kind == "H1":
        ok = ok and c["hi"] is not None and c["hi"] < 0
    if ok:
        return "holds"
    return "worse" if u["hi"] < -margins[0] or w["lo"] > margins[1] else "inconclusive"


def compare(job: tuple) -> dict:
    kind, x_id, y_id, x, y, margins = job
    res = ST.compare_runs(y, x, y_id, x_id)  # stats.py reports its second setup minus its first
    m = {r["key"]: r for r in res["measures"]}
    out = {"set": kind, "x": x_id, "y": y_id, "questions": res["questions"], "measures": res["measures"],
           "exact": {"usable": exact(x, y, usable, True, margins[0]),
                     "confidently_wrong": exact(x, y, wrong, False, margins[1])}}
    return out | ({"verdict": decide(kind, m, margins)} if kind != "secondary" else {})


def at_small(qs: list[dict], layer: str) -> set[str]:
    """Questions whose required items all exist in the small company."""
    lines = (ROOT / "build" / f"index.{layer}.small.jsonl").read_text().splitlines()
    ids = {json.loads(x)["id"] for x in lines}
    return {q["id"] for q in qs if set(q["required_context"][layer]) <= ids}


def h4(cells: dict[str, list[dict]]) -> dict:
    """Confidently wrong rate by whether every required item reached the model."""
    runs = [r for rs in cells.values() for r in scored(first(rs)) if r["condition"]["strategy"] in CHOOSING]
    by = {"below_1": [r for r in runs if r["context"]["recall"] is not None and r["context"]["recall"] < 1],
          "full": [r for r in runs if r["context"]["recall"] == 1],
          "nothing_required": [r for r in runs if r["context"]["recall"] is None]}
    return {k: {"confidently_wrong": share(v, wrong), "usable": share(v, usable)} for k, v in by.items()}


def h5(cells: dict[str, list[dict]], buried: set[str], kinds: dict[str, str]) -> dict:
    out = {}
    for cid, rs in cells.items():
        s = scored(first(rs))
        out[cid] = {"buried": share([r for r in s if r["question_id"] in buried], usable),
                    "other": share([r for r in s if r["question_id"] not in buried], usable),
                    "by_kind": {k: share([r for r in s if kinds[r["question_id"]] == k], usable)
                                for k in sorted(set(kinds.values()))}}
    return out


def agreement(cells: dict[str, list[dict]], rep: dict) -> dict:
    """How often a question's three runs come out the same: on the exact outcome, and on usable or not."""
    out = {}
    for cid in rep["cells"]:
        sets = [[r for r in cells[cid] if r["question_id"] == q] for q in rep["questions"]]
        out[cid] = {"questions": len(sets),
                    "same_outcome": sum(len({r["grade"]["outcome"] for r in s}) == 1 for s in sets),
                    "same_usable": sum(len({usable(r) for r in s}) == 1 for s in sets)}
    return out


def analyse(p: dict, cells: dict[str, list[dict]], qs: list[dict], workers: int = WORKERS) -> dict:
    n = p["statistics"]["noninferiority"]
    margins = (n["usable_margin_points"] / 100, n["confidently_wrong_margin_points"] / 100)
    r1 = {k: first(v) for k, v in cells.items()}
    jobs = [(h, x, y, r1[x], r1[y], margins) for h in ("H1", "H2", "H3") for x, y in p["hypotheses"][h]["comparisons"]]
    jobs += [("secondary", x, y, r1[x], r1[y], margins) for x, y in p["secondary"]]
    same = at_small(qs, p["layer"])
    jobs += [("H2_same_facts", x, y, *([r for r in r1[c] if r["question_id"] in same] for c in (x, y)), margins)
             for x, y in p["hypotheses"]["H2"]["comparisons"]]
    with ProcessPoolExecutor(workers) as pool:
        comparisons = list(pool.map(compare, jobs))
    return {"cells": {c["id"]: c | profile(r1[c["id"]]) for c in p["cells"]}, "comparisons": comparisons,
            "H4": h4(cells), "H5": h5(cells, set(p["hypotheses"]["H5"]["questions"]), {q["id"]: q["kind"] for q in qs}),
            "agreement": agreement(cells, p["repeat_check"])}


def pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.0f}%"


def show(res: dict) -> None:
    print(f"{'cell':<22}{'usable':>8}{'conf.wrong':>12}{'$/usable':>10}{'recall':>8}{'median':>8}{'p95':>6}  failed")
    for cid, c in res["cells"].items():
        cpu = f"${c['cost_per_usable']:.4f}" if c["cost_per_usable"] else "n/a"
        print(f"{cid:<22}{pct(c['usable']['rate']):>8}{pct(c['confidently_wrong']['rate']):>12}{cpu:>10}"
              f"{pct(c['recall']):>8}{c['median_s']:>7.0f}s{c['p95_s']:>5.0f}s  {len(c['failed'])}"
              + (" FLAGGED" if c["flagged"] else ""))
    for c in res["comparisons"]:
        print(f"\n{c['set']}: {c['x']} minus {c['y']}: {c.get('verdict', 'no verdict, secondary')}")
        for m in c["measures"]:
            if m["key"] not in ("right", "confidently_wrong", "cost_per_right"):
                continue
            if m["effect"] is None:
                print(f"   {m['label']:<24} undefined")
                continue
            unit = " pts" if m["scale"] == "points" else "%"
            print(f"   {m['label']:<24}{m['effect'] * 100:>+7.1f}{unit}  95% [{m['lo'] * 100:+.1f}, {m['hi'] * 100:+.1f}]"
                  f"  p={m['p']:.3f}")
        for k, e in c["exact"].items():
            print(f"   worse on {k}: {len(e['worse'])} of {e['questions']} questions, at most "
                  f"{pct(e['worse_share_upper'])}" + (" (wider than the margin)" if e["wider_than_margin"] else ""))
    print("\nH4", json.dumps(res["H4"]))
    for cid, h in res["H5"].items():
        print(f"H5 {cid:<22} buried {h['buried']['k']}/{h['buried']['n']}  other {h['other']['k']}/{h['other']['n']}")
    print("agreement", json.dumps(res["agreement"]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--partial", action="store_true", help="check the runs so far, without grades")
    a = ap.parse_args()
    p, qs = plan(), Q.load("test")
    cells = load(p, "runs.jsonl" if a.partial else "graded.jsonl")
    problems = check(p, cells, [q["id"] for q in qs])
    for x in problems[:20]:
        print(("so far: " if a.partial else "problem: ") + x)
    if a.partial:
        for cid, rs in cells.items():
            if rs:
                print(cid, json.dumps(health(rs)))
        return 0
    if problems:
        print(f"{len(problems)} problems; not analysing")
        return 1
    res = analyse(p, cells, qs)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1) + "\n")
    show(res)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

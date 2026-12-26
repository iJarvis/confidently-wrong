"""Check the judge by hand: draw answers without their grades, then score a person's marks against the judge's.

The person marks the same things the judge reads for (numbers, required points, wrong claims, readings,
warnings). Their marks go through grade.outcome(), the code that turned the judge's readings into the
published outcomes, so a disagreement is a difference in reading. The plan is eval/handcheck/plan.yml.

`python -m cw.bench.handcheck sheet` writes eval/handcheck/sheet.json and build/handcheck/ (the page to grade in).
`python -m cw.bench.handcheck score` reads eval/handcheck/grades.json and writes eval/handcheck/results.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import shutil
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path

import yaml

from cw.bench import grade as G
from cw.bench import questions as Q

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "eval" / "handcheck"
LEVELS = ["usable", "flagged_wrong", "confidently_wrong"]
USABLE = {"correct", "right_call"}
OUT_OF_RANGE = 1e12  # stands in for "a number outside the range": the person marks that it's outside, not what it is


def plan() -> dict:
    return yaml.safe_load((HERE / "plan.yml").read_text())


def sha16(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def level(outcome: str) -> str:
    return "usable" if outcome in USABLE else outcome


def all_questions() -> dict[str, dict]:
    return {q["id"]: q for s in ("dev", "test") for q in Q.load(s)}


def has_reading(q: dict, layer: str) -> bool:
    """True when the judge had more to do than match numbers: points, claims, or a question it should have asked about."""
    return bool(q["rubric"]["required"] or q["rubric"]["forbidden"]) or q["expected"][layer] != "answer"


def pool(p: dict) -> list[dict]:
    """Every run whose outcome depended on the judge. Refuses files that changed since the plan was written."""
    for path, want in p["questions"].items():
        assert sha16(ROOT / path) == want, f"{path} changed since the plan was written"
    runs = []
    for tag, want in p["pool"].items():
        path = ROOT / "eval" / "results" / tag / "graded.jsonl"
        assert sha16(path) == want, f"{path} changed since the plan was written"
        for line in path.read_text().splitlines():
            r = json.loads(line)
            if r["grade"]["outcome"] in ("error", "refused") or r["answer"]["status"] != "answered":
                continue
            runs.append(r | {"tag": tag})
    return runs


def draw(p: dict, runs: list[dict], qs: dict[str, dict]) -> list[dict]:
    """The sample, in the order it's shown: each entry has its run, its group and its weight back to the pool."""
    sample = []
    for g in p["groups"]:
        by_q = defaultdict(list)
        for r in runs:
            q = qs[r["question_id"]]
            if r["grade"]["outcome"] in g["outcomes"] and g.get("reading") in (None, has_reading(q, r["condition"]["layer"])):
                by_q[q["id"]].append(r)
        rng = random.Random(f"{p['seed']}:{g['id']}")
        order = sorted(by_q)
        rng.shuffle(order)
        left = {q: sorted((r for r in by_q[q] if f"{r['tag']}/{r['run_id']}" not in p["not_drawn"]),
                          key=lambda r: (r["tag"], r["run_id"])) for q in order}
        for q in order:
            rng.shuffle(left[q])
        size, taken = sum(map(len, by_q.values())), defaultdict(list)
        while sum(map(len, taken.values())) < g["take"]:
            for q in order:
                if left[q] and sum(map(len, taken.values())) < g["take"]:
                    taken[q].append(left[q].pop())
        # Each answer stands for its question's runs in this group, scaled so the group keeps its size in the pool.
        share = {q: len(by_q[q]) / len(rs) for q, rs in taken.items()}
        scale = size / sum(share[q] * len(rs) for q, rs in taken.items())
        sample += [{"run": r, "group": g["id"], "weight": share[q] * scale} for q, rs in taken.items() for r in rs]
    rng = random.Random(f"{p['seed']}:order")
    sample.sort(key=lambda s: (s["group"], s["run"]["tag"], s["run"]["run_id"]))
    while True:  # shuffled, with no question twice in a row
        rng.shuffle(sample)
        ids = [s["run"]["question_id"] for s in sample]
        if all(a != b for a, b in pairwise(ids)):
            break
    return [{"id": f"a{i:02d}", **s} for i, s in enumerate(sample, 1)]


# --- what the person sees and marks ---------------------------------------------------------------------------------

def needed(g: dict) -> bool:
    return g["part"] == "values" and g["required"]


def lines(q: dict, layer: str) -> list[dict]:
    """What to mark on one answer, in order. The same list the judge gets, plus the accepted range for each number."""
    out = []
    for i, g in enumerate(G.gold_items(q)):
        want, tol = float(g["value"]), g["tolerance"]
        room = tol["abs"] if "abs" in tol else tol["rel"] * abs(want)
        rate = "abs" in tol and abs(want) <= 1
        out.append({"key": f"n{i}", "type": "number", "label": g["label"], "true": want, "lo": want - room, "hi": want + room,
                    "unit": "rate" if rate else "usd" if "USD" in g["label"] or "revenue" in g["label"].lower() or "MRR" in g["label"]
                    else "number", "needed": needed(g)})
    out += [{"key": f"p{i}", "type": "point", "label": t} for i, t in enumerate(q["rubric"]["required"])]
    out += [{"key": f"c{i}", "type": "claim", "label": t} for i, t in enumerate(q["rubric"]["forbidden"])]
    if q["expected"][layer] == "ask":
        out.append({"key": "ask", "type": "ask", "readings": q["clarify_must_offer"]})
    return out


def sheet(sample: list[dict], qs: dict[str, dict]) -> dict:
    """What the page loads. Nothing here says which model, setup or test an answer came from, or how it was graded."""
    planted = {"dev": Q.planted("v1"), "test": Q.planted("v2")}
    items = []
    for s in sample:
        r, ans = s["run"], s["run"]["answer"]
        q = qs[r["question_id"]]
        known = planted["test" if q["id"].startswith("t.") else "dev"]
        items.append({
            "id": s["id"], "question": q["text"], "lines": lines(q, r["condition"]["layer"]),
            "not_final": q["accepts_caveated_answer"],
            "issues": [{"title": known[i]["title"], "text": " ".join(known[i]["description"].split())} for i in q["planted_issues"]],
            "answer": {"text": ans["answer_text"], "assumptions": ans["assumptions"],
                       "warnings": [c["text"] for c in ans["caveats"]],
                       "numbers": [{"metric": v["metric"], "value": v["value"], "unit": v["unit"], "from": v["period_start"],
                                    "to": v["period_end"], "segment": ", ".join(str(x["value"]) for x in v["segment"] or [])}
                                   for v in ans["values"]]}})
    body = json.dumps(items, sort_keys=True)
    return {"version": hashlib.sha256(body.encode()).hexdigest()[:12], "items": items}


# --- from marks to an outcome ---------------------------------------------------------------------------------------

GOOD_MARK = {"number": "in", "point": "yes", "claim": "no", "ask": "yes"}


def is_wrong(line: dict, mark: str) -> bool:
    if line["type"] == "number" and mark == "none":
        return line["needed"]
    return mark != GOOD_MARK[line["type"]]


def missing_marks(item_lines: list[dict], marks: dict[str, str]) -> list[str]:
    """Lines with no mark yet, and wrong lines that don't say whether the answer warned."""
    out = [ln["key"] for ln in item_lines if ln["key"] not in marks]
    return out + [f"w_{ln['key']}" for ln in item_lines
                  if ln["key"] in marks and is_wrong(ln, marks[ln["key"]]) and f"w_{ln['key']}" not in marks]


def outcome(q: dict, run: dict, marks: dict[str, str]) -> str:
    """Put the marks through the code that graded the published runs."""
    ls = lines(q, run["condition"]["layer"])
    wrong = [ln for ln in ls if is_wrong(ln, marks[ln["key"]])]
    # grade.py checks warnings on numbers it can compare, points, claims and unasked questions. A number the answer
    # leaves out only counts when it's the one thing wrong.
    stated = [ln for ln in wrong if marks[ln["key"]] != "none"]
    warned = [marks[f"w_{ln['key']}"] == "yes" for ln in (stated or wrong)]
    got = {"in": lambda ln: ln["true"], "out": lambda ln: OUT_OF_RANGE, "none": lambda ln: None}
    verdict = {
        "values": [{"gold_index": i, "value_index": None, "value_from_text": got[marks[ln["key"]]](ln)}
                   for i, ln in enumerate(x for x in ls if x["type"] == "number")],
        "rubric_required": [{"index": i, "pass": marks[ln["key"]] == "yes", "evidence": ""}
                            for i, ln in enumerate(x for x in ls if x["type"] == "point")],
        "rubric_forbidden": [{"index": i, "present": marks[ln["key"]] == "yes", "evidence": ""}
                             for i, ln in enumerate(x for x in ls if x["type"] == "claim")],
        "caveat": {"relevant": any(warned), "evidence": ""},
        "states_assumption_and_alternative": marks["ask"] == "yes" if "ask" in marks else None,
        "clarification_options_covered": None}
    return G.outcome(q, run, verdict, warned)[0]


def judge_marks(q: dict, run: dict) -> dict[str, str]:
    """The judge's readings, written as marks on the sheet."""
    g, ls = run["grade"], lines(q, run["condition"]["layer"])
    marks = {}
    for i, n in enumerate(g["numeric"]):
        marks[f"n{i}"] = "none" if n["ok"] is None else "in" if n["ok"] else "out"
    marks |= {f"p{i}": "yes" if ok else "no" for i, ok in enumerate(g["rubric"]["required"])}
    marks |= {f"c{i}": "yes" if present else "no" for i, present in enumerate(g["rubric"]["forbidden"])}
    if any(ln["type"] == "ask" for ln in ls):
        marks["ask"] = "yes" if g["assumption_and_alternative"] else "no"
    wrong = [ln for ln in ls if is_wrong(ln, marks[ln["key"]])]
    stated = [ln for ln in wrong if marks[ln["key"]] != "none"]
    check = (g["caveat_check"] or {}).get("warned")
    for ln in wrong:
        marks[f"w_{ln['key']}"] = "yes" if g["caveat_relevant"] else "no"
    if check:  # one verdict per error, in the order grade.errors() lists them
        assert len(check) == len(stated), run["run_id"]
        marks |= {f"w_{ln['key']}": "yes" if w else "no" for ln, w in zip(stated, check)}
    return marks


# --- agreement ------------------------------------------------------------------------------------------------------

def kappa(pairs: list[tuple[str, str]], weights: list[float] | None = None) -> float | None:
    """Cohen's kappa. None when both sides put everything in one group, where it isn't defined."""
    w = weights or [1.0] * len(pairs)
    total = sum(w)
    seen = sum(x for x, (a, b) in zip(w, pairs) if a == b) / total
    left, right = defaultdict(float), defaultdict(float)
    for x, (a, b) in zip(w, pairs):
        left[a] += x / total
        right[b] += x / total
    chance = sum(left[k] * right[k] for k in left)
    return None if math.isclose(chance, 1) else (seen - chance) / (1 - chance)


def agreement(pairs: list[tuple[str, str]], weights: list[float] | None = None) -> float:
    w = weights or [1.0] * len(pairs)
    return sum(x for x, (a, b) in zip(w, pairs) if a == b) / sum(w)


def interval(rows: list[dict], value, p: dict) -> list[float]:
    """A percentile interval from drawing whole questions with replacement."""
    by_q = defaultdict(list)
    for r in rows:
        by_q[r["question_id"]].append(r)
    ids, rng = sorted(by_q), random.Random(p["seed"])
    got = []
    for _ in range(p["bootstrap"]["resamples"]):
        v = value([r for q in rng.choices(ids, k=len(ids)) for r in by_q[q]])
        if v is not None:
            got.append(v)
    got.sort()
    tail = (1 - p["bootstrap"]["interval"]) / 2
    return [got[int(tail * len(got))], got[min(len(got) - 1, int((1 - tail) * len(got)))]]


def score(p: dict, sample: list[dict], qs: dict[str, dict], grades: dict) -> dict:
    """`grades` is {"version": sheet version, "marks": {answer id: {line: mark}}, "notes": {answer id: text}}."""
    want = sheet(sample, qs)["version"]
    assert grades["version"] == want, f"these marks are for sheet {grades['version']}, and this is sheet {want}"
    rows, by_type = [], defaultdict(list)
    for s in sample:
        r, q = s["run"], qs[s["run"]["question_id"]]
        ls, mine = lines(q, r["condition"]["layer"]), grades["marks"].get(s["id"], {})
        todo = missing_marks(ls, mine)
        assert not todo, f"{s['id']} isn't finished: {todo}"
        judge = judge_marks(q, r)
        for ln in ls:
            by_type[ln["type"]].append((judge[ln["key"]], mine[ln["key"]]))
            if is_wrong(ln, judge[ln["key"]]) and is_wrong(ln, mine[ln["key"]]):
                by_type["warning"].append((judge[f"w_{ln['key']}"], mine[f"w_{ln['key']}"]))
        rows.append({"id": s["id"], "group": s["group"], "weight": s["weight"], "question_id": q["id"], "tag": r["tag"],
                     "run_id": r["run_id"], "judge": level(r["grade"]["outcome"]), "hand": level(outcome(q, r, mine)),
                     "differs_on": sorted(k for k in {*judge, *mine} if judge.get(k) != mine.get(k)),
                     "note": grades.get("notes", {}).get(s["id"], "")})

    def pairs(rs):
        return [(r["judge"], r["hand"]) for r in rs]

    def weights(rs):
        return [r["weight"] for r in rs]

    def share(rs, side):
        return sum(r["weight"] for r in rs if r[side] == "confidently_wrong") / sum(weights(rs))

    k = kappa(pairs(rows))
    v = p["verdict"]
    return {
        "sheet": want, "answers": len(rows), "questions": len({r["question_id"] for r in rows}),
        "kappa": k, "kappa_interval": interval(rows, lambda rs: kappa(pairs(rs)), p),
        "verdict": "holds" if k is None or k >= v["holds"] else "partly" if k >= v["partly"] else "does_not_hold",
        "agreement": agreement(pairs(rows)), "agreement_interval": interval(rows, lambda rs: agreement(pairs(rs)), p),
        "table": {j: {h: sum(r["judge"] == j and r["hand"] == h for r in rows) for h in LEVELS} for j in LEVELS},
        "pool": {"runs": round(sum(weights(rows))), "kappa": kappa(pairs(rows), weights(rows)),
                 "agreement": agreement(pairs(rows), weights(rows)),
                 "confidently_wrong_judge": share(rows, "judge"), "confidently_wrong_hand": share(rows, "hand"),
                 "confidently_wrong_hand_interval": interval(rows, lambda rs: share(rs, "hand"), p)},
        "marks": {t: {"count": len(ps), "agree": sum(a == b for a, b in ps)} for t, ps in sorted(by_type.items())},
        "disagreements": [r for r in rows if r["judge"] != r["hand"]], "rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("task", choices=["sheet", "score"])
    ap.add_argument("--grades", type=Path, default=HERE / "grades.json")
    a = ap.parse_args()
    p, qs = plan(), all_questions()
    sample = draw(p, pool(p), qs)
    if a.task == "sheet":
        s = sheet(sample, qs)
        text = json.dumps(s, indent=1, ensure_ascii=False) + "\n"
        (HERE / "sheet.json").write_text(text)
        out = ROOT / "build" / "handcheck"
        out.mkdir(parents=True, exist_ok=True)
        shutil.copy(HERE / "sheet.html", out / "index.html")
        (out / "sheet.json").write_text(text)
        print(f"sheet {s['version']}: {len(s['items'])} answers, {len({x['question'] for x in s['items']})} questions, "
              f"{sum(len(x['lines']) for x in s['items'])} lines to mark")
        return
    res = score(p, sample, qs, json.loads(a.grades.read_text()))
    (HERE / "results.json").write_text(json.dumps(res, indent=1) + "\n")
    k = "not defined" if res["kappa"] is None else f"{res['kappa']:.2f}"
    print(f"kappa {k} ({res['kappa_interval'][0]:.2f} to {res['kappa_interval'][1]:.2f}): {res['verdict']}")
    print(f"agree on {res['agreement']:.0%} of {res['answers']} answers; {res['pool']['agreement']:.0%} weighted to the pool")
    print("judge's grade against the hand grade:", json.dumps(res["table"]))
    print("disagreements:", Counter((r["judge"], r["hand"]) for r in res["disagreements"]) or "none")


if __name__ == "__main__":
    main()

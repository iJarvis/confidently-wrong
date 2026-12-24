"""How sure the results are: paired statistics for two setups answering the same questions.

The unit is the question. The repeats of one question almost always come out the same, so 3 repeats
of 20 questions carry about as much information as 20 data points, not 60. Every interval here
resamples whole questions, keeping a question's repeats and both setups together (a paired bootstrap,
clustered by question). The test swaps the two setups' runs within each question (a paired
permutation test). A difference is called clear only when its 95% interval leaves out zero; otherwise
it is inconclusive, whatever its size. `python -m cw.bench.stats --tag m1b-dev`
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import random
import statistics
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[2]
GOOD = {"correct", "right_call"}
SEED = 20261221
N_BOOT = 10_000
N_PERM = 20_000  # random swaps when there are too many questions to try every one
EXACT_UP_TO = 16  # questions that differ between setups; up to here every swap is tried
Z_95, Z_80 = 1.959964, 0.841621


@dataclass(frozen=True)
class Cell:
    """One question's runs in one setup, reduced to what the measures need."""
    n: int  # runs graded (failed runs left out)
    good: int  # right answers, or asked or declined when it should
    bad: int  # confidently wrong
    runs: int  # all runs, failed ones included (they cost money too)
    cost: float  # answer calls, plus routing calls such as Haiku's picks
    sql: int
    times: tuple[float, ...]
    outcomes: tuple[str, ...]


@dataclass(frozen=True)
class Measure:
    key: str
    label: str
    scale: str  # "points": B minus A, in percentage points; "relative": B over A, minus 1
    better: str  # "higher" or "lower"
    value: Callable[[list[Cell]], float]
    parts: Callable[[Cell], tuple]  # what the measure reads from a cell; cells equal here swap to no effect


def _ratio(num: float, den: float) -> float:
    return num / den if den else math.inf


MEASURES = [
    Measure("right", "Right answers", "points", "higher",
            lambda cs: _ratio(sum(c.good for c in cs), sum(c.n for c in cs)), lambda c: (c.good, c.n)),
    Measure("confidently_wrong", "Confidently wrong", "points", "lower",
            lambda cs: _ratio(sum(c.bad for c in cs), sum(c.n for c in cs)), lambda c: (c.bad, c.n)),
    Measure("cost_per_right", "Cost per right answer", "relative", "lower",
            lambda cs: _ratio(sum(c.cost for c in cs), sum(c.good for c in cs)), lambda c: (c.cost, c.good)),
    Measure("cost_per_question", "Cost per question", "relative", "lower",
            lambda cs: _ratio(sum(c.cost for c in cs), sum(c.runs for c in cs)), lambda c: (c.cost, c.runs)),
    Measure("sql_per_question", "SQL queries per question", "relative", "lower",
            lambda cs: _ratio(sum(c.sql for c in cs), sum(c.runs for c in cs)), lambda c: (c.sql, c.runs)),
    Measure("median_time", "Median time per answer", "relative", "lower",
            lambda cs: statistics.median(t for c in cs for t in c.times), lambda c: tuple(sorted(c.times))),
]


def _cell(rs: list[dict]) -> Cell:
    scored = [r for r in rs if r["grade"]["outcome"] != "error"]
    return Cell(n=len(scored), good=sum(r["grade"]["outcome"] in GOOD for r in scored),
                bad=sum(r["grade"]["outcome"] == "confidently_wrong" for r in scored), runs=len(rs),
                cost=sum((r["cost_usd"]["api_equivalent"] or 0) + (r["cost_usd"].get("routing") or 0) for r in rs),
                sql=sum(r["sql_calls"] for r in rs),
                times=tuple(r["latency_ms"]["total"] / 1000 for r in rs),
                outcomes=tuple(r["grade"]["outcome"] for r in rs))


def pair_cells(runs_a: list[dict], runs_b: list[dict]) -> dict[str, tuple[Cell, Cell]]:
    """Question id to (a's cell, b's cell), for questions both sets of runs answered."""
    by_a, by_b = defaultdict(list), defaultdict(list)
    for r in runs_a:
        by_a[r["question_id"]].append(r)
    for r in runs_b:
        by_b[r["question_id"]].append(r)
    return {q: (_cell(by_a[q]), _cell(by_b[q])) for q in sorted(set(by_a) & set(by_b))}


def condition(r: dict) -> str:
    """The runner's name for the run's setup: layer-strategy, plus the size for the medium and large companies."""
    c = r["condition"]
    name = f"{c['layer']}-{c['strategy']}"
    return name if c.get("size", "small") == "small" else f"{name}-{c['size']}"


def cells(graded: list[dict], a: str, b: str) -> dict[str, tuple[Cell, Cell]]:
    """Question id to (setup a's cell, setup b's cell), for questions both setups answered."""
    return pair_cells([r for r in graded if condition(r) == a], [r for r in graded if condition(r) == b])


def effect(m: Measure, va: float, vb: float) -> float:
    if m.scale == "points":
        return vb - va
    return vb / va - 1 if va and math.isfinite(va) and math.isfinite(vb) else math.nan


def _test_stat(m: Measure, va: float, vb: float) -> float:
    """Symmetric in the two setups, so swapping them flips the sign."""
    if m.scale == "points":
        return vb - va
    return math.log(vb / va) if va > 0 and vb > 0 and math.isfinite(va) and math.isfinite(vb) else 0.0


def _pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, round(p * (len(xs) - 1))))]


def _num(x: float) -> float | None:
    return x if x is not None and math.isfinite(x) else None


def verdict(m: Measure, lo: float | None, hi: float | None) -> str:
    if lo is None or hi is None:
        return "undefined"
    if lo > 0:
        return "better" if m.better == "higher" else "worse"
    if hi < 0:
        return "better" if m.better == "lower" else "worse"
    return "inconclusive"


def permutation_p(m: Measure, pairs: list[tuple[Cell, Cell]], rng: random.Random) -> tuple[float, str]:
    """Two-sided p-value: how often swapping setups within questions gives a difference at least this big."""
    obs = abs(_test_stat(m, m.value([a for a, _ in pairs]), m.value([b for _, b in pairs])))
    fixed = [p for p in pairs if m.parts(p[0]) == m.parts(p[1])]  # swapping these changes nothing
    free = [p for p in pairs if m.parts(p[0]) != m.parts(p[1])]

    def stat(flips) -> float:
        side_a = [a for a, _ in fixed] + [b if f else a for (a, b), f in zip(free, flips)]
        side_b = [b for _, b in fixed] + [a if f else b for (a, b), f in zip(free, flips)]
        return abs(_test_stat(m, m.value(side_a), m.value(side_b)))

    if len(free) <= EXACT_UP_TO:
        hits = [stat(f) >= obs - 1e-12 for f in itertools.product((0, 1), repeat=len(free))]
        return sum(hits) / len(hits), "exact"
    hits = sum(stat([rng.random() < 0.5 for _ in free]) >= obs - 1e-12 for _ in range(N_PERM))
    return (hits + 1) / (N_PERM + 1), f"{N_PERM:,} random swaps"


def better_on(m: Measure, a: Cell, b: Cell) -> int:
    """1 if setup b did better on this question, -1 if worse, 0 if tied."""
    va, vb = m.value([a]), m.value([b])
    if va == vb or (math.isinf(va) and math.isinf(vb)):
        return 0
    return (1 if vb > va else -1) * (1 if m.better == "higher" else -1)


def compare(graded: list[dict], a: str, b: str, n_boot: int = N_BOOT, seed: int = SEED) -> dict:
    """Two setups within one set of graded runs, by their condition ids."""
    return compare_pairs(cells(graded, a, b), a, b, n_boot, seed)


def compare_runs(runs_a: list[dict], runs_b: list[dict], a: str, b: str, n_boot: int = N_BOOT,
                 seed: int = SEED) -> dict:
    """Two sets of runs on the same questions, such as a baseline and another model."""
    return compare_pairs(pair_cells(runs_a, runs_b), a, b, n_boot, seed)


def compare_pairs(pairs_by_q: dict[str, tuple[Cell, Cell]], a: str, b: str, n_boot: int = N_BOOT,
                  seed: int = SEED) -> dict:
    qids = list(pairs_by_q)
    pairs = [pairs_by_q[q] for q in qids]
    n_q = len(qids)
    rng = random.Random(seed)
    draws = [[rng.randrange(n_q) for _ in range(n_q)] for _ in range(n_boot)]
    repeats = max(c.runs for p in pairs for c in p)

    out = []
    for m in MEASURES:
        va, vb = m.value([p[0] for p in pairs]), m.value([p[1] for p in pairs])
        eff = effect(m, va, vb)
        boot = []
        for d in draws:
            e = effect(m, m.value([pairs[i][0] for i in d]), m.value([pairs[i][1] for i in d]))
            if math.isfinite(e):
                boot.append(e)
        if len(boot) < 2 or not math.isfinite(eff):  # e.g. cost per right answer when a setup got none right
            out.append({"key": m.key, "label": m.label, "scale": m.scale, "better": m.better, "a": _num(va),
                        "b": _num(vb), "effect": None, "lo": None, "hi": None, "p": None, "p_method": None,
                        "wins": None, "losses": None, "ties": None, "verdict": "undefined", "questions_needed": None})
            continue
        lo, hi = _pct(boot, 0.025), _pct(boot, 0.975)
        p, how = permutation_p(m, pairs, random.Random(seed + 1))
        wl = [better_on(m, x, y) for x, y in pairs]
        # Questions needed for an 80% chance that the interval leaves out zero, if the true difference is this
        # size and questions vary as much as these do (normal approximation; the interval narrows as 1/sqrt(n)).
        if m.scale == "points":
            se, size = statistics.stdev(boot), abs(eff)
        else:
            se, size = statistics.stdev(math.log1p(e) for e in boot if e > -1), abs(math.log1p(eff))
        need = math.ceil(n_q * ((Z_95 + Z_80) * se / size) ** 2) if size > 0 and se > 0 else None
        row = {"key": m.key, "label": m.label, "scale": m.scale, "better": m.better, "a": va, "b": vb,
               "effect": eff, "lo": lo, "hi": hi, "p": p, "p_method": how,
               "wins": wl.count(1), "losses": wl.count(-1), "ties": wl.count(0),
               "verdict": verdict(m, lo, hi), "questions_needed": need}
        if m.scale == "points":
            # The same interval if every run were treated as independent: what you get if you ignore that
            # repeats of a question agree. Shown to explain why the clustered interval is wider.
            runs_a = [x for p in pairs for x in _flat(m, p[0])]
            runs_b = [x for p in pairs for x in _flat(m, p[1])]
            nb = []
            for _ in range(n_boot):
                sa = [runs_a[rng.randrange(len(runs_a))] for _ in runs_a]
                sb = [runs_b[rng.randrange(len(runs_b))] for _ in runs_b]
                nb.append(sum(sb) / len(sb) - sum(sa) / len(sa))
            row["if_runs_independent"] = {"lo": _pct(nb, 0.025), "hi": _pct(nb, 0.975)}
        out.append(row)

    agree = sum(len(set(c.outcomes)) == 1 for p in pairs for c in p)  # every repeat got the same outcome
    return {"unit": "question", "a": a, "b": b, "questions": n_q, "repeats": repeats, "boot": n_boot, "seed": seed,
            "agreement": {"same": agree, "cells": 2 * n_q}, "measures": out}


def _flat(m: Measure, c: Cell) -> list[int]:
    """A cell's runs as 0/1 for a rate measure."""
    hit = c.good if m.key == "right" else c.bad
    return [1] * hit + [0] * (c.n - hit)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--a", default="raw-none")
    ap.add_argument("--b", default="modeled-everything")
    x = ap.parse_args()
    out = ROOT / "eval" / "results" / x.tag
    graded = [json.loads(line) for line in (out / "graded.jsonl").read_text().splitlines()]
    if not cells(graded, x.a, x.b):
        print(f"{x.tag} doesn't have both {x.a} and {x.b} on any question; nothing to compare "
              f"(a model screen tag is compared by cw.bench.screen)")
        return
    res = compare(graded, x.a, x.b) | {"tag": x.tag}
    (out / "stats.json").write_text(json.dumps(res, indent=1))
    print(f"{res['questions']} questions x {res['repeats']} repeats; repeats agree on "
          f"{res['agreement']['same']} of {res['agreement']['cells']} question-setup pairs")
    for r in res["measures"]:
        f = (lambda v: f"{v * 100:+.0f} pts") if r["scale"] == "points" else (lambda v: f"{v * 100:+.0f}%")
        print(f"{r['label']:<26} {f(r['effect']):>8}  95% [{f(r['lo'])}, {f(r['hi'])}]  p={r['p']:.3f}  "
              f"W/L/T {r['wins']}/{r['losses']}/{r['ties']}  {r['verdict']:<12} need {r['questions_needed']}")


if __name__ == "__main__":
    main()

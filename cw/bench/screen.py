"""Model screen: does a cheaper or lower-effort model answer as well as the baseline, given the context?

Reads the plan in eval/screens/<name>.yml, written before any screen run, and compares each config's
graded runs with the baseline's on the same questions. The comparison is paired and clustered by
question, as in stats.py. A config is non-inferior when its right-answer rate is credibly no more than
the plan's margin below the baseline's and its confidently wrong rate no more than the guard margin
above. Costs are API-equivalent estimates from what Claude Code reports for each run.
`python -m cw.bench.screen m2-models` writes eval/screens/m2-models.json.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path

import yaml

from cw.bench import stats as ST

ROOT = Path(__file__).resolve().parents[2]
SCREENS = ROOT / "eval" / "screens"
# Published API prices in USD per million tokens, read on 22 Dec 2026 from
# https://platform.claude.com/docs/en/about-claude/pricing. Claude Code writes the prompt cache for 1 hour.
# Haiku 5.5 is priced for prompts up to 100,000 tokens, which every run here is.
PRICES = {
    "claude-opus-5-5": {"input": 4.0, "cache_write": 8.0, "cache_read": 0.20, "output": 20.0},
    "claude-sonnet-5-5": {"input": 2.0, "cache_write": 4.0, "cache_read": 0.10, "output": 10.0},
    "claude-haiku-5-5": {"input": 0.10, "cache_write": 0.20, "cache_read": 0.01, "output": 0.50},
}
PRICE_TOLERANCE = 0.001  # dollars per run; Claude Code's small Haiku side call adds about $0.0002


def load(tag: str, cond: str) -> list[dict] | None:
    path = ROOT / "eval" / "results" / tag / "graded.jsonl"
    if not path.exists():
        return None
    return [r for r in (json.loads(line) for line in path.read_text().splitlines()) if ST.condition(r) == cond]


def p95(xs: list[float]) -> float:
    xs = sorted(xs)
    return xs[max(0, math.ceil(0.95 * len(xs)) - 1)]


def profile(runs: list[dict]) -> dict:
    scored = [r for r in runs if r["grade"]["outcome"] != "error"]
    good = sum(r["grade"]["outcome"] in ST.GOOD for r in scored)
    cost = [r["cost_usd"]["api_equivalent"] or 0 for r in runs]
    t = [r["latency_ms"]["total"] / 1000 for r in runs]
    return {"runs": len(runs), "errors": len(runs) - len(scored),
            "right": good / len(scored) if scored else None,
            "confidently_wrong": sum(r["grade"]["outcome"] == "confidently_wrong" for r in scored) / len(scored)
            if scored else None,
            "cost_per_question": statistics.mean(cost), "cost_per_right": sum(cost) / good if good else None,
            "median_s": statistics.median(t), "p95_s": p95(t),
            "sql_per_question": statistics.mean(r["sql_calls"] for r in runs),
            "output_tokens": statistics.mean((r.get("usage") or {}).get("output", 0) for r in runs)}


def price_check(runs: list[dict], model: str) -> dict:
    """Does the cost Claude Code reports match the answer model's tokens at published prices?"""
    rate = PRICES[model]
    off = [abs(sum((r.get("usage") or {}).get(k, 0) * v / 1e6 for k, v in rate.items())
               - (r["cost_usd"]["api_equivalent"] or 0)) for r in runs if r.get("usage")]
    return {"runs": len(off), "max_off_usd": round(max(off), 4) if off else None,
            "ok": bool(off) and max(off) <= PRICE_TOLERANCE}


def decide(cmp: dict, decision: dict) -> dict:
    """The plan's rule. Margins are in points; intervals are fractions."""
    by = {m["key"]: m for m in cmp["measures"]}
    p, g = by[decision["primary"]], by[decision["guard"]]
    margin, guard = decision["margin_points"] / 100, decision["guard_margin_points"] / 100
    primary_ok, guard_ok = p["lo"] > -margin, g["hi"] < guard
    worse = p["hi"] < -margin or g["lo"] > guard
    verdict = "non-inferior" if primary_ok and guard_ok else "worse" if worse else "inconclusive"
    return {"verdict": verdict, "primary_ok": primary_ok, "guard_ok": guard_ok}


def binom_upper(k: int, n: int, alpha: float = 0.025) -> float:
    """Exact (Clopper-Pearson) upper bound on a share after k of n, one-sided at alpha."""
    if k >= n:
        return 1.0
    lo, hi = k / n, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        tail = sum(math.comb(n, i) * mid ** i * (1 - mid) ** (n - i) for i in range(k + 1))
        lo, hi = (mid, hi) if tail > alpha else (lo, mid)
    return hi


def exact_check(cmp: dict, decision: dict) -> dict:
    """Added after seeing the results. When the two configs tie on every question, the bootstrap
    interval shrinks to zero width, which overstates certainty. This bounds the share of questions
    where the config does worse on the primary measure, using only the count of such questions, and
    asks whether that share is below the margin. A question lost counts as the whole question lost,
    so this is the worst case."""
    m = next(x for x in cmp["measures"] if x["key"] == decision["primary"])
    n, k = cmp["questions"], m["losses"]
    bound, margin = binom_upper(k, n), decision["margin_points"] / 100
    need = next(q for q in range(n, 10_000) if binom_upper(k, q) < margin)
    return {"losses": k, "questions": n, "worse_share_upper": bound, "within_margin": bound < margin,
            "questions_needed_same_losses": need}


def frontier(points: dict[str, dict]) -> list[str]:
    """Configs no other config beats on both right answers and cost per question (point estimates)."""
    out = []
    for k, a in points.items():
        beaten = any(b["right"] >= a["right"] and b["cost_per_question"] <= a["cost_per_question"]
                     and (b["right"] > a["right"] or b["cost_per_question"] < a["cost_per_question"])
                     for j, b in points.items() if j != k)
        if not beaten:
            out.append(k)
    return out


def run_comparisons(name: str, plan: dict) -> dict:
    """A plan with `comparisons`: each one pairs two (tag, condition) cells on the questions both answered."""
    out = []
    for c in plan["comparisons"]:
        ra, rb = load(c["a"]["tag"], c["a"]["condition"]), load(c["b"]["tag"], c["b"]["condition"])
        if not ra or not rb:
            out.append({"id": c["id"], "label": c["label"], "missing": True})
            continue
        cmp = ST.compare_runs(ra, rb, f"{c['a']['tag']}:{c['a']['condition']}", f"{c['b']['tag']}:{c['b']['condition']}")
        m = next(x for x in cmp["measures"] if x["key"] == "right")
        out.append({"id": c["id"], "label": c["label"], "a": c["a"] | profile(ra), "b": c["b"] | profile(rb),
                    "vs": cmp, "exact_worse": {"losses": m["losses"], "upper": binom_upper(m["losses"], cmp["questions"])},
                    "exact_better": {"wins": m["wins"], "upper": binom_upper(m["wins"], cmp["questions"])}})
    return {"name": name, "plan": plan, "comparisons": out}


def print_comparisons(res: dict) -> None:
    for c in res["comparisons"]:
        print(f"\n{c['label']}" + (": not run yet" if c.get("missing") else ""))
        if c.get("missing"):
            continue
        for m in c["vs"]["measures"]:
            f = (lambda v: f"{v * 100:+.0f} pts") if m["scale"] == "points" else (lambda v: f"{v * 100:+.0f}%")
            if m["effect"] is None or m["lo"] is None:
                print(f"   {m['label']:<26} n/a")
                continue
            print(f"   {m['label']:<26} {f(m['a'])[1:] if m['scale'] == 'points' else ''}"
                  f"{f(m['effect']):>9} [{f(m['lo'])}, {f(m['hi'])}]  better/worse/same {m['wins']}/{m['losses']}/{m['ties']}"
                  f"  p={m['p']:.3f}  {m['verdict']}")


def run(name: str) -> dict:
    plan = yaml.safe_load((SCREENS / f"{name}.yml").read_text())
    if "comparisons" in plan:
        return run_comparisons(name, plan)
    base = plan["baseline"]
    base_runs = load(base["tag"], plan["condition"])
    if not base_runs:
        raise SystemExit(f"no graded baseline runs in {base['tag']}")
    vol = plan["volume_per_month"]
    rows = {"baseline": {"label": f"{base['model'].replace('claude-', '').replace('-5-5', ' 5.5').title()}, "
                                  f"{base['effort']} effort (baseline)",
                         "model": base["model"], "effort": base["effort"], "tag": base["tag"], **profile(base_runs),
                         "prices": price_check(base_runs, base["model"])}}
    for c in plan["configs"]:
        runs = load(c["tag"], plan["condition"])
        if not runs:
            continue
        cmp = ST.compare_runs(base_runs, runs, "baseline", c["tag"])
        rows[c["tag"]] = {"label": c["label"], "model": c["model"], "effort": c["effort"], "tag": c["tag"],
                          **profile(runs), "vs_baseline": cmp, **decide(cmp, plan["decision"]),
                          "exact": exact_check(cmp, plan["decision"]),
                          "prices": price_check(runs, c["model"])}
    for r in rows.values():
        r["monthly_usd"] = r["cost_per_question"] * vol
        r["monthly_saving_usd"] = (rows["baseline"]["cost_per_question"] - r["cost_per_question"]) * vol
    return {"name": name, "plan": plan, "frontier": frontier(rows), "configs": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("name", nargs="?", default="m2-models")
    res = run(ap.parse_args().name)
    (SCREENS / f"{res['name']}.json").write_text(json.dumps(res, indent=1))
    if "comparisons" in res:
        print_comparisons(res)
        return
    vol = res["plan"]["volume_per_month"]
    for k, r in res["configs"].items():
        if not r["prices"]["ok"]:
            print(f"warning: {r['label']}: reported cost is up to ${r['prices']['max_off_usd']} off published prices")
    print(f"{'config':<34}{'right':>7}{'conf.wrong':>11}{'$/question':>11}{'$/right':>9}{'median':>8}{'p95':>7}"
          f"{f'$/month @{vol:,}':>17}  verdict")
    for k, r in res["configs"].items():
        v = r.get("vs_baseline")
        right = next((m for m in v["measures"] if m["key"] == "right"), None) if v else None
        ex = r.get("exact")
        note = (f"{r['verdict']}  (right {right['effect'] * 100:+.0f} pts, 95% {right['lo'] * 100:+.0f} to "
                f"{right['hi'] * 100:+.0f}; worse on {ex['losses']}/{ex['questions']} questions, could be up to "
                f"{ex['worse_share_upper'] * 100:.0f}%)") if v else "baseline"
        cpr = f"${r['cost_per_right']:.3f}" if r["cost_per_right"] is not None else "n/a"
        print(f"{r['label']:<34}{r['right'] * 100:>6.0f}%{r['confidently_wrong'] * 100:>10.0f}%"
              f"{r['cost_per_question']:>11.4f}{cpr:>9}{r['median_s']:>7.0f}s{r['p95_s']:>6.0f}s"
              f"{r['monthly_usd']:>17,.0f}  {note}{'  [frontier]' if k in res['frontier'] else ''}")


if __name__ == "__main__":
    main()

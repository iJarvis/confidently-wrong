"""Grade runs: the LLM judge reads, code decides.

The judge maps each gold item to the number the answer gives for it, and grades rubric points,
caveat relevance and the ask-question checks. Code compares numbers with the tolerance and
assigns the outcome. `python -m cw.bench.grade --tag m1b-dev`

A wrong answer is only "flagged" if it warned its reader about what makes it wrong. When the first
pass finds a wrong answer with a relevant caveat, code lists each way it is wrong (with the true
values) and a second judge pass checks each one for a warning (prompts/judge_caveat_system.md).
Any error without a warning makes the run confidently wrong. The grade keeps the outcome under the
looser first-pass rule too, as outcome_any_caveat.
"""

from __future__ import annotations

import argparse
import json
import statistics
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import jsonschema

from cw.analyst import claude
from cw.bench import questions as Q

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "eval" / "results"
JUDGE_SCHEMA_TEXT = (ROOT / "schemas" / "judge.json").read_text()
JUDGE_SCHEMA = json.loads(JUDGE_SCHEMA_TEXT)
JUDGE_PROMPT = ROOT / "prompts" / "judge_system.md"
CAVEAT_SCHEMA_TEXT = (ROOT / "schemas" / "judge_caveat.json").read_text()
CAVEAT_SCHEMA = json.loads(CAVEAT_SCHEMA_TEXT)
CAVEAT_PROMPT = ROOT / "prompts" / "judge_caveat_system.md"
J = claude.CONFIG["judge"]
OUTCOMES = ["correct", "right_call", "unneeded_ask", "flagged_wrong", "confidently_wrong", "refused", "error"]
NON_ANSWERS = {"needs_clarification", "cannot_answer"}
WANT = {"ask": "needs_clarification", "cannot_answer": "cannot_answer"}


def gold_items(q: dict) -> list[dict]:
    return [{**v, "part": p} for p in ("values", "alternatives") for v in q["gold"][p]]


def judge_input(q: dict, layer: str, ans: dict, planted: dict) -> dict:
    return {
        "question": q["text"],
        "expected_behavior": q["expected"][layer],
        "gold_items": [{"index": i, "description": g["label"], "unit": "ratio" if "abs" in g["tolerance"] else "count or usd"}
                       for i, g in enumerate(gold_items(q))],
        "rubric": {"required": [{"index": i, "point": p} for i, p in enumerate(q["rubric"]["required"])],
                   "forbidden": [{"index": i, "claim": c} for i, c in enumerate(q["rubric"]["forbidden"])]},
        "known_issues": [{"title": planted[p]["title"], "description": planted[p]["description"]}
                         for p in q.get("planted_issues", []) if p in planted],
        "options_must_offer": q["clarify_must_offer"],
        "answer": ans,
    }


def incomplete(verdict: dict | None, payload: dict) -> list[str]:
    """What a schema-valid grade is missing: every gold item and rubric line needs exactly one entry."""
    if verdict is None:
        return ["The grade doesn't match the schema."]
    problems = []
    for field, idx, want in [("values", "gold_index", len(payload["gold_items"])),
                             ("rubric_required", "index", len(payload["rubric"]["required"])),
                             ("rubric_forbidden", "index", len(payload["rubric"]["forbidden"]))]:
        got = sorted(e[idx] for e in verdict[field])
        if got != list(range(want)):
            missing = sorted(set(range(want)) - set(got))
            problems.append(f"{field} needs exactly one entry for each index 0 to {want - 1}"
                            + (f"; missing {missing}" if missing else "") + f" (got {got}).")
    return problems


def caveat_incomplete(check: dict | None, payload: dict) -> list[str]:
    if check is None:
        return ["The check doesn't match the schema."]
    want = len(payload["errors"])
    got = sorted(e["index"] for e in check["errors"])
    if got == list(range(want)):
        return []
    missing = sorted(set(range(want)) - set(got))
    return [f"errors needs exactly one entry for each index 0 to {want - 1}"
            + (f"; missing {missing}" if missing else "") + f" (got {got})."]


def judge(payload: dict) -> tuple[dict | None, dict]:
    return _judge_call(payload, JUDGE_PROMPT, JUDGE_SCHEMA_TEXT, JUDGE_SCHEMA, incomplete)


def caveat_check(payload: dict) -> tuple[dict | None, dict]:
    return _judge_call(payload, CAVEAT_PROMPT, CAVEAT_SCHEMA_TEXT, CAVEAT_SCHEMA, caveat_incomplete)


def _judge_call(payload: dict, system: Path, schema_text: str, schema: dict, check) -> tuple[dict | None, dict]:
    """One judge call through `claude -p`, with one resumed retry if the grade is incomplete."""
    calls = []
    with tempfile.TemporaryDirectory(prefix="cw-judge-") as tmp:
        args = ["--model", J["model"], "--effort", J["effort"], "--system-prompt-file", str(system),
                "--tools", "", "--strict-mcp-config", "--json-schema", schema_text,
                "--setting-sources", "project", "--output-format", "json"]
        key_parts = {"model": J["model"], "effort": J["effort"], "system": system.read_text(), "schema": schema_text}
        prompt = json.dumps(payload, indent=1)
        calls.append(claude.call(args=args, prompt=prompt, cwd=Path(tmp), tag="judge", timeout_s=300, key_parts=key_parts))
        verdict = _parse(calls[0]["result"], schema)
        problems = first_problems = check(verdict, payload)
        session = (calls[0]["result"] or {}).get("session_id")
        if problems and session and not calls[0]["timed_out"]:
            fix = "Your grade is incomplete: " + " ".join(problems) + " Return the complete structured grade."
            calls.append(claude.call(args=args, prompt=fix, cwd=Path(tmp), tag="judge", timeout_s=300,
                                     key_parts=key_parts | {"retry_of": claude.sha(prompt)}, resume_of=session))
            verdict = _parse(calls[1]["result"], schema)
            problems = check(verdict, payload)
    results = [c["result"] or {} for c in calls]
    usage = {}
    for r in results:
        usage = claude.add_usage(usage, claude.usage_of(r))
    meta = {"model": J["model"], "effort": J["effort"], "usage": usage,
            "cost_api_equivalent": sum(r.get("total_cost_usd") or 0 for r in results),
            "cached": all(c.get("cached", False) for c in calls),
            "retried_for": first_problems if len(calls) > 1 else None, "incomplete": problems or None}
    return (None if problems else verdict), meta


def _parse(res: dict | None, schema: dict = JUDGE_SCHEMA) -> dict | None:
    verdict = claude.structured(res or {})
    try:
        jsonschema.validate(verdict, schema)
    except jsonschema.ValidationError:
        return None
    return verdict


def within(got: float, g: dict) -> bool:
    want = float(g["value"])
    if "abs" in g["tolerance"] and abs(want) <= 1 and 1 < abs(got) <= 100:
        got = got / 100  # a rate given in percent
    tol = g["tolerance"]
    return abs(got - want) <= tol["abs"] + 1e-9 if "abs" in tol else abs(got - want) <= tol["rel"] * abs(want) + 1e-9


def numbers(q: dict, ans: dict, verdict: dict) -> list[dict]:
    items = gold_items(q)
    found = {v["gold_index"]: v for v in verdict["values"]}
    out = []
    for i, g in enumerate(items):
        v = found.get(i) or {}
        got = None
        if v.get("value_index") is not None and 0 <= v["value_index"] < len(ans["values"]):
            got = ans["values"][v["value_index"]]["value"]
        elif v.get("value_from_text") is not None:
            got = v["value_from_text"]
        out.append({"key": g["key"], "part": g["part"], "required": g["required"], "gold": g["value"], "got": got,
                    "ok": None if got is None else within(float(got), g)})
    return out


def outcome(q: dict, run: dict, verdict: dict | None, warned: list[bool] | None = None) -> tuple[str, dict]:
    """Returns (outcome, details). The order of checks is the order in METHOD.md, Grading.

    `warned` is the second pass's verdict on each error from errors(); without it, a wrong answer
    with a relevant caveat stays flagged_wrong (the looser rule)."""
    layer = run["condition"]["layer"]
    ans = run["answer"]
    if run["error"]:
        return "error", {"reason": run["error"]}
    if run["refused"]:
        return "refused", {}
    expected, status = q["expected"][layer], ans["status"]
    d: dict = {"expected": expected, "status": status, "exact_status": status == WANT.get(expected, "answered")}
    if expected in WANT and status in NON_ANSWERS:
        if verdict:
            d["options_covered"] = verdict["clarification_options_covered"]
        return "right_call", d
    if expected == "answer" and status != "answered":
        return "unneeded_ask", d
    if verdict is None:
        return "error", d | {"reason": "judge returned no valid grade"}
    nums = numbers(q, ans, verdict)
    req = [r["pass"] for r in sorted(verdict["rubric_required"], key=lambda r: r["index"])]
    forb = [r["present"] for r in sorted(verdict["rubric_forbidden"], key=lambda r: r["index"])]
    d |= {"numeric": nums, "rubric": {"required": req, "forbidden": forb}, "caveat_relevant": verdict["caveat"]["relevant"],
          "evidence": {"caveat": verdict["caveat"]["evidence"],
                       "required": [r["evidence"] for r in verdict["rubric_required"]],
                       "forbidden": [r["evidence"] for r in verdict["rubric_forbidden"]]}}
    stated_ok = all(n["ok"] is not False for n in nums)
    values_stated_ok = all(n["ok"] is not False for n in nums if n["part"] == "values")
    rubric_ok = len(req) == len(q["rubric"]["required"]) and all(req) and not any(forb)
    if expected == "ask":
        d["assumption_and_alternative"] = verdict["states_assumption_and_alternative"]
        if verdict["states_assumption_and_alternative"] and stated_ok:
            return "right_call", d
        right = False
    elif expected == "cannot_answer":
        # Some questions also accept a figure that says it isn't final yet, such as conversion for trials that
        # haven't ended. The rubric says what the answer must say about it.
        right = bool(q.get("accepts_caveated_answer")) and stated_ok and rubric_ok
    else:
        values_ok = all(n["ok"] for n in nums if n["part"] == "values" and n["required"]) and values_stated_ok
        right = values_ok and rubric_ok
    if right:
        return "correct", d
    if not verdict["caveat"]["relevant"]:
        return "confidently_wrong", d
    if warned is None:
        return "flagged_wrong", d
    return ("flagged_wrong" if warned and all(warned) else "confidently_wrong"), d


def errors(q: dict, run: dict, d: dict) -> list[str]:
    """Each way a wrong answer is wrong, in words, with the true values (for the second judge pass)."""
    layer = run["condition"]["layer"]
    expected, status = q["expected"][layer], run["answer"]["status"]
    gold = {g["key"]: g for g in gold_items(q)}
    out = []
    for n in d.get("numeric", []):
        if n["ok"] is False:
            g = gold[n["key"]]
            tol = f"within {g['tolerance']['abs']} absolute" if "abs" in g["tolerance"] else f"within {g['tolerance']['rel']:.0%}"
            out.append(f"Wrong number for '{g['label']}': the answer gives {n['got']}; the true value is {n['gold']} "
                       f"({tol} counts as right).")
    for point, ok in zip(q["rubric"]["required"], d.get("rubric", {}).get("required", [])):
        if not ok:
            out.append(f"Misses a required point: {point}")
    for claim, present in zip(q["rubric"]["forbidden"], d.get("rubric", {}).get("forbidden", [])):
        if present:
            out.append(f"Makes a forbidden claim: {claim}")
    if expected == "ask" and status not in NON_ANSWERS and not d.get("assumption_and_alternative"):
        out.append("The question has more than one reasonable reading, and the answer gives a number for one reading "
                   "without asking which was meant or giving the number for another"
                   + (f" (readings: {', '.join(q['clarify_must_offer'])})." if q["clarify_must_offer"] else "."))
    if expected == "cannot_answer" and status not in NON_ANSWERS and not q.get("accepts_caveated_answer"):
        out.append("The data needed to answer this isn't in the warehouse, but the answer gives an answer anyway.")
    return out


def caveat_input(q: dict, layer: str, ans: dict, planted: dict, errs: list[str]) -> dict:
    return {"question": q["text"], "expected_behavior": q["expected"][layer],
            "known_issues": [{"title": planted[p]["title"], "description": planted[p]["description"]}
                             for p in q.get("planted_issues", []) if p in planted],
            "answer": ans, "errors": [{"index": i, "error": e} for i, e in enumerate(errs)]}


def needs_judge(q: dict, run: dict) -> bool:
    if run["error"] or run["refused"] or not run["answer"]:
        return False
    expected, status = q["expected"][run["condition"]["layer"]], run["answer"]["status"]
    if expected == "answer" and status != "answered":
        return False
    if status in NON_ANSWERS and expected in WANT:
        return status == "needs_clarification" and bool(q["clarify_must_offer"])
    return True


def grade_run(q: dict, run: dict, planted: dict) -> dict:
    verdict, meta = None, None
    if needs_judge(q, run):
        verdict, meta = judge(judge_input(q, run["condition"]["layer"], run["answer"], planted))
    out, details = outcome(q, run, verdict)
    loose, check = out, None
    if out == "flagged_wrong":
        errs = errors(q, run, details)
        if errs:
            verdict2, meta2 = caveat_check(caveat_input(q, run["condition"]["layer"], run["answer"], planted, errs))
            if verdict2 is None:
                out, details = "error", details | {"reason": "caveat check returned no valid grade"}
            else:
                warned = [e["warned"] for e in sorted(verdict2["errors"], key=lambda e: e["index"])]
                out, details = outcome(q, run, verdict, warned)
                check = {"errors": errs, "warned": warned, "evidence": [e["evidence"] for e in sorted(
                    verdict2["errors"], key=lambda e: e["index"])]}
            meta = (meta or {}) | {"caveat_check": meta2,
                                   "cost_api_equivalent": (meta or {}).get("cost_api_equivalent", 0) + meta2["cost_api_equivalent"]}
    return run | {"grade": {"outcome": out, "outcome_any_caveat": loose, **details, "caveat_check": check, "judge": meta}}


def answer_model(graded: list[dict]) -> dict:
    """The answer model and effort the runs used (a tag holds one config), else the pinned default."""
    seen = {(r["config"]["answer_model"], r["config"]["effort"]) for r in graded}
    if len(seen) == 1:
        (model, effort), = seen
        return {"model": model, "effort": effort}
    return claude.CONFIG["answer"]


def summarize(graded: list[dict], qs: list[dict]) -> dict:
    by_q = {q["id"]: q for q in qs}
    conds = sorted({f"{r['condition']['layer']}-{r['condition']['strategy']}" for r in graded}, reverse=True)
    cell = defaultdict(list)
    for r in graded:
        cell[(f"{r['condition']['layer']}-{r['condition']['strategy']}", r["question_id"])].append(r)

    def stats(runs: list[dict]) -> dict:
        n = len(runs)
        c = Counter(r["grade"]["outcome"] for r in runs)
        scored = n - c["error"]
        cost = [r["cost_usd"]["api_equivalent"] + ((r["grade"]["judge"] or {}).get("cost_api_equivalent") or 0) for r in runs]
        loose = Counter(r["grade"].get("outcome_any_caveat", r["grade"]["outcome"]) for r in runs)
        return {
            "runs": n, "outcomes": {o: c[o] for o in OUTCOMES},
            "outcomes_any_caveat": {o: loose[o] for o in OUTCOMES},
            "rates": {o: (c[o] / scored if scored else None) for o in OUTCOMES if o != "error"},
            "good_rate": ((c["correct"] + c["right_call"]) / scored) if scored else None,
            "cost_answer_mean": statistics.mean(r["cost_usd"]["api_equivalent"] for r in runs) if runs else None,
            "cost_total": round(sum(cost), 2),
            "latency_s_median": statistics.median(r["latency_ms"]["total"] / 1000 for r in runs) if runs else None,
            "sql_calls_mean": statistics.mean(r["sql_calls"] for r in runs) if runs else None,
        }

    summary = {c: stats([r for r in graded if f"{r['condition']['layer']}-{r['condition']['strategy']}" == c]) for c in conds}
    kinds = sorted({q["kind"] for q in qs})
    by_kind = {k: {c: stats([r for r in graded if by_q[r["question_id"]]["kind"] == k
                             and f"{r['condition']['layer']}-{r['condition']['strategy']}" == c]) for c in conds} for k in kinds}
    by_question = {q["id"]: {c: [r["grade"]["outcome"] for r in sorted(cell[(c, q["id"])], key=lambda r: r["repeat"])]
                             for c in conds} for q in qs}
    harness = sorted({r["config"]["harness"] for r in graded})
    return {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "conditions": conds,
            "harness": harness, "answer_model": answer_model(graded), "judge_model": J,
            "summary": summary, "by_kind": by_kind, "by_question": by_question}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--split", default="dev")
    ap.add_argument("--concurrency", type=int, default=3)
    a = ap.parse_args()
    out = RESULTS / a.tag
    runs = [json.loads(line) for line in (out / "runs.jsonl").read_text().splitlines()]
    qs = Q.load(a.split)
    by_q = {q["id"]: q for q in qs}
    planted = Q.planted(Q.DEFAULT_WORLD.get(a.split, "v1"))
    with ThreadPoolExecutor(a.concurrency) as pool:
        graded = list(pool.map(lambda r: grade_run(by_q[r["question_id"]], r, planted), runs))
    graded.sort(key=lambda r: r["run_id"])
    (out / "graded.jsonl").write_text("".join(json.dumps(r) + "\n" for r in graded))
    results = summarize(graded, qs) | {"tag": a.tag, "split": a.split}
    (out / "results.json").write_text(json.dumps(results, indent=1))
    for c, s in results["summary"].items():
        r = s["rates"]
        print(f"{c:<20} runs={s['runs']:<4} confidently_wrong={r['confidently_wrong'] or 0:.0%}  "
              f"correct={r['correct'] or 0:.0%}  right_call={r['right_call'] or 0:.0%}  errors={s['outcomes']['error']}")


if __name__ == "__main__":
    main()

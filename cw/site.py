"""Build the showcase page from a graded results tag. `python -m cw.site --tag m1b-dev`

Writes site/index.html with the data inlined (it works from a file and on GitHub Pages) and
site/data/<tag>.json with the same data.
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from cw.bench import prereg as P
from cw.bench import questions as Q
from cw.bench import stats as ST
from cw.analyst.prompt import personas

ROOT = Path(__file__).resolve().parents[1]
TOKENS_FILE = ROOT / "eval" / "prompt_tokens.json"
SITE = ROOT / "site"
CONDITIONS = [{"id": "raw-none", "layer": "Raw data", "ctx": "No context"},
              {"id": "modeled-everything", "layer": "Modeled data", "ctx": "Everything in the prompt"}]
KIND_LABELS = {"lookup": "Lookup", "diagnosis": "Diagnosis", "definition_sensitive": "Definition",
               "ambiguous": "Ambiguous", "no_data": "No data"}
KIND_ORDER = ["lookup", "diagnosis", "definition_sensitive", "ambiguous", "no_data"]
BEHAVIOR = {"answer": "answer", "ask": "ask which one it means, or answer with its assumption and the other number",
            "cannot_answer": "say the data isn't in the warehouse"}
COMPANY = ("Shiftnook is a made-up team-scheduling app: Free, Pro ($15) and Team ($49) plans, web, iOS and Android "
           "apps, and billing through Stripe, the App Store and Google Play. A seeded simulation writes seven months "
           "of its data, its documents and the true answer to every question. The analyst sees either the raw "
           "exports or a dbt-modeled layer with documented metrics, a known-issue register and the company docs.")


def prompt_tokens(run: dict) -> int:
    """The run's prompt size: measured by cw.analyst.measure when that file has it, else the 4-characters estimate."""
    measured = json.loads(TOKENS_FILE.read_text())["prompts"] if TOKENS_FILE.exists() else {}
    c = run["condition"]
    hit = measured.get(f"{c['layer']}-{c['strategy']}-{run['persona']}")
    return hit["tokens"] if hit else run["route"]["tokens_packed"]


def unit(g: dict) -> str:
    if "abs" in g["tolerance"]:
        return "ratio"
    return "usd" if "USD" in g["label"] else "count"


def fmt(v, u: str) -> str:
    if v is None:
        return "n/a"
    v = float(v)
    if u == "ratio":
        return f"{v * 100:.1f}%" if abs(v) <= 1 else f"{v:.1f}%"
    if u == "usd":
        return f"${v:,.0f}"
    return f"{v:,.0f}"


def label(outcome: str, status: str | None) -> str:
    if outcome == "right_call":
        return {"needs_clarification": "Asked, as it should", "cannot_answer": "Declined, as it should"}.get(
            status, "Answered with both readings")
    return {"correct": "Correct", "flagged_wrong": "Wrong, but flagged", "unneeded_ask": "Asked when it didn't need to",
            "confidently_wrong": "Confidently wrong", "refused": "Refused", "error": "Run failed"}[outcome]


def pct(x: float) -> int:
    return round(100 * x)


GOOD = {"correct", "right_call"}
# Every other outcome a graded run can have, as the table by kind of question words it.
REST = {"confidently_wrong": "confidently wrong", "flagged_wrong": "wrong, but flagged",
        "unneeded_ask": "asked when it didn't need to", "refused": "refused"}
# Why the raw data can't show an issue, for the issues that only context reveals. Keyed by issue id.
UNSEEN = {"issue.store_receipt_lag": "App Store and Google Play renewals reach the warehouse up to a week after the "
                                     "charge, and nothing in a row shows the delay, so a subscription that renewed looks "
                                     "lapsed."}
# Why raw answers to a why-question got the numbers wrong though they named the cause. Shown only while the
# question is among those misses.
MISSED = {"q.wau_jump_sep": "it counted signed-out visitors as weekly active users, which the agreed definition leaves out"}


TOKENS = ("input", "cache_write", "cache_read", "output")


def token_rates(graded: list[dict]) -> dict | None:
    """Dollars per token of each kind, fitted to the cost Claude Code reports for each run (least squares).
    The page uses them to split a run's cost by kind of token. None if the fit is off by more than $0.001."""
    rs = [r for r in graded if r.get("usage") and r["cost_usd"]["api_equivalent"]]
    if len(rs) < 8:
        return None
    X = [[float(r["usage"].get(k, 0)) for k in TOKENS] for r in rs]
    y = [r["cost_usd"]["api_equivalent"] for r in rs]
    n = len(TOKENS)
    A = [[sum(x[i] * x[j] for x in X) for j in range(n)] + [sum(x[i] * v for x, v in zip(X, y))] for i in range(n)]
    for c in range(n):  # Gaussian elimination with partial pivoting
        piv = max(range(c, n), key=lambda i: abs(A[i][c]))
        A[c], A[piv] = A[piv], A[c]
        if abs(A[c][c]) < 1e-12:
            return None
        for i in range(n):
            if i != c:
                f = A[i][c] / A[c][c]
                A[i] = [a - f * b for a, b in zip(A[i], A[c])]
    rate = {k: A[i][n] / A[i][i] for i, k in enumerate(TOKENS)}
    if max(abs(sum(rate[k] * x[i] for i, k in enumerate(TOKENS)) - v) for x, v in zip(X, y)) > 0.001:
        return None
    return rate


def story(graded: list[dict], qs: list[dict], summary: dict, planted: dict) -> dict:
    """The findings the page leads with, computed from the graded runs so they can't drift from the data."""
    A, B = CONDITIONS[0]["id"], CONDITIONS[1]["id"]
    cond = lambda r: f"{r['condition']['layer']}-{r['condition']['strategy']}"
    cell = defaultdict(list)
    for r in sorted(graded, key=lambda r: r["repeat"]):
        cell[(r["question_id"], cond(r))].append(r)
    byq = {q["id"]: q for q in qs}
    out: dict = {}

    # 1. Confidently wrong without context, right with it.
    cw = []
    for q in qs:
        ra, rb = cell[(q["id"], A)], cell[(q["id"], B)]
        bad = [r for r in ra if r["grade"]["outcome"] == "confidently_wrong"]
        if not bad or not rb or not all(r["grade"]["outcome"] in GOOD for r in rb):
            continue
        g = q["gold"]["values"][0] if q["gold"]["values"] else None
        num = lambda r: next((n["got"] for n in r["grade"].get("numeric", []) if g and n["key"] == g["key"]), None)
        cited = [i for i in q.get("planted_issues", []) if any(i in (r["answer"] or {}).get("context_ids", []) for r in rb)]
        u = unit(g) if g else "count"
        cw.append({"id": q["id"], "text": q["text"], "runs": len(bad), "of": len(ra),
                   "label": g["label"] if g else None, "raw": fmt(num(bad[0]), u), "truth": fmt(g["value"], u) if g else None,
                   "modeled": fmt(num(rb[0]), u),
                   "off": f"{abs(num(bad[0]) / g['value'] - 1) * 100:.1f}%" if g and num(bad[0]) else None,
                   "dir": ("low" if num(bad[0]) < g["value"] else "high") if g and num(bad[0]) else None,
                   "rawCaveats": [c["text"] for c in (bad[0]["answer"] or {}).get("caveats", [])][:2],
                   "cited": [planted[i]["title"] for i in cited],
                   "unseen": next((UNSEEN[i] for i in q.get("planted_issues", []) if i in UNSEEN), None)})
    out["cw"] = cw
    out["cwTotal"] = {"raw": summary[A]["n_bad"], "modeled": summary[B]["n_bad"],
                      "questions": len({c["id"] for c in cw})}

    # 2. Definitions and lookups: the agreed metric instead of the analyst's own, or a question back.
    def good(kind, c):
        rs = [r for q in qs if q["kind"] == kind for r in cell[(q["id"], c)]]
        return {"good": sum(r["grade"]["outcome"] in GOOD for r in rs), "n": len(rs)}
    asks = Counter(r["question_id"] for r in graded if cond(r) == A and r["grade"]["outcome"] == "unneeded_ask")
    out["definitions"] = {"definition": {c: good("definition_sensitive", c) for c in (A, B)},
                          "lookup": {c: good("lookup", c) for c in (A, B)},
                          "asks": {"raw": sum(asks.values()), "modeled": sum(1 for r in graded if cond(r) == B and r["grade"]["outcome"] == "unneeded_ask"),
                                   "questions": [byq[k]["text"] for k, _ in asks.most_common()]}}

    # 3. Less work per answer, and where the money goes: cost per run split by kind of token.
    rate = token_rates(graded)
    out["work"] = {}
    for c in (A, B):
        rs = [r for r in graded if cond(r) == c and r.get("usage")]
        mean = {k: statistics.mean(r["usage"].get(k, 0) for r in rs) for k in TOKENS}
        out["work"][c] = {k: summary[c][k] for k in ("sql", "turns", "t", "cost", "cpr", "tokens")} | {
            "out_tokens": round(mean["output"]), "read_tokens": round(mean["cache_read"]),
            "ctx_tokens": round(statistics.mean(prompt_tokens(r) for r in rs)),
            "parts": {k: mean[k] * rate[k] for k in TOKENS} if rate else None}
    out["rates"] = {k: v * 1e6 for k, v in rate.items()} if rate else None

    # 4. Where context made it worse: ambiguous questions it stopped asking about.
    amb = [q for q in qs if q["kind"] == "ambiguous"]
    worse = []
    for q in amb:
        ra, rb = cell[(q["id"], A)], cell[(q["id"], B)]
        ga, gb = sum(r["grade"]["outcome"] in GOOD for r in ra), sum(r["grade"]["outcome"] in GOOD for r in rb)
        if gb < ga:
            picks = Counter(c for r in rb for c in (r["answer"] or {}).get("context_ids", []) if c.startswith("metric."))
            worse.append({"text": q["text"], "raw": ga, "modeled": gb, "of": len(rb), "offers": q["clarify_must_offer"],
                          "picked": picks.most_common(1)[0][0].split(".", 1)[1].replace("_", " ") if picks else None})
    out["worse"] = worse
    out["ambiguous"] = {c: good("ambiguous", c) for c in (A, B)}

    # 5. Why-questions: how often each setup named the cause (every required point, no forbidden claim),
    # whatever its numbers.
    def cause(c):
        rs = [r for q in qs if q["kind"] == "diagnosis" for r in cell[(q["id"], c)]]
        ok = sum(bool(r["grade"].get("rubric", {}).get("required")) and all(r["grade"]["rubric"]["required"])
                 and not any(r["grade"]["rubric"].get("forbidden", [])) for r in rs)
        return {"cause": ok, "good": sum(r["grade"]["outcome"] in GOOD for r in rs), "n": len(rs)}
    out["diagnosis"] = {c: cause(c) for c in (A, B)}
    out["diagnosisFirst"] = next(q["text"] for q in qs if q["kind"] == "diagnosis")
    misses = {r["question_id"] for q in qs if q["kind"] == "diagnosis" for r in cell[(q["id"], A)]
              if r["grade"]["outcome"] not in GOOD}
    out["diagnosisMisses"] = [{"text": byq[i]["text"], "why": MISSED.get(i)} for i in sorted(misses)]
    out["diagnosisQs"] = sum(q["kind"] == "diagnosis" for q in qs)
    return out


KEEP = ("label", "model", "effort", "tag", "runs", "right", "confidently_wrong", "cost_per_question", "cost_per_right",
        "median_s", "p95_s", "sql_per_question", "output_tokens", "monthly_usd", "verdict", "exact")


def slips(tag: str, cond: str, qtext: dict[str, str]) -> list[dict]:
    """A screen config's confidently wrong runs: the question and the first number it got wrong."""
    path = ROOT / "eval" / "results" / tag / "graded.jsonl"
    out = []
    for r in (json.loads(line) for line in path.read_text().splitlines()):
        if r["grade"]["outcome"] != "confidently_wrong" or ST.condition(r) != cond:
            continue
        miss = next((n for n in r["grade"].get("numeric", []) if n.get("ok") is False), None)
        out.append({"q": qtext.get(r["question_id"], r["question_id"]), "repeat": r["repeat"],
                    "got": miss and miss["got"], "gold": miss and miss["gold"]})
    return out


def screen(tag: str, qtext: dict[str, str]) -> dict | None:
    """The model screen whose baseline is this tag, as written by cw.bench.screen, trimmed for the page."""
    for path in sorted((ROOT / "eval" / "screens").glob("*.json")):
        res = json.loads(path.read_text())
        if res["plan"].get("baseline", {}).get("tag") != tag:
            continue
        configs = []
        for key, c in res["configs"].items():
            row = {k: c.get(k) for k in KEEP} | {"key": key, "frontier": key in res["frontier"],
                                                 "slips": slips(c["tag"], res["plan"]["condition"], qtext)}
            if "vs_baseline" in c:
                row["vs"] = {m["key"]: {k: m[k] for k in ("effect", "lo", "hi", "wins", "losses", "ties", "verdict")}
                             for m in c["vs_baseline"]["measures"]}
            configs.append(row)
        return {"name": res["name"], "decision": res["plan"]["decision"], "volume": res["plan"]["volume_per_month"],
                "repeats": res["plan"]["repeats"], "questions": res["configs"][next(iter(res["configs"]))]["runs"]
                // res["plan"]["repeats"], "configs": configs}
    return None


def agree(tag: str, cond: str) -> list[int]:
    """[questions whose repeats all came out the same way, questions] for one setup."""
    by = defaultdict(list)
    for line in (ROOT / "eval" / "results" / tag / "graded.jsonl").read_text().splitlines():
        r = json.loads(line)
        if ST.condition(r) == cond:
            by[r["question_id"]].append(r["grade"]["outcome"])
    return [sum(len(set(v)) == 1 for v in by.values()), len(by)]


def compare(tag: str) -> list[dict]:
    """Screens that list comparisons between cells, where one cell is this tag, trimmed for the page."""
    out = []
    for path in sorted((ROOT / "eval" / "screens").glob("*.json")):
        res = json.loads(path.read_text())
        cs = [c for c in res.get("comparisons", []) if not c.get("missing")]
        if not any(tag in (c["a"]["tag"], c["b"]["tag"]) for c in cs):
            continue
        side = lambda x: {k: x[k] for k in ("tag", "condition", "right", "confidently_wrong", "cost_per_right",
                                           "median_s", "sql_per_question")} | {"agree": agree(x["tag"], x["condition"])}
        out.append({"name": res["name"], "comparisons": [
            {"id": c["id"], "label": c["label"], "a": side(c["a"]), "b": side(c["b"]),
             "vs": {m["key"]: {k: m[k] for k in ("effect", "lo", "hi", "p", "verdict")} for m in c["vs"]["measures"]}}
            for c in cs]})
    return out


# The test set's setups, in the order the page lists them, and how many context items each company size has.
FINDING = ["H-none-small", "H-everything-small", "H-everything-medium", "H-search-medium", "H-lookup-medium",
           "H-picks-medium", "H-search-large", "H-lookup-large", "H-picks-large", "O-everything-medium",
           "O-search-large", "O-lookup-large"]
ITEMS = {"small": 55, "medium": 1294, "large": 12820}
WAYS = {"none": "no context", "everything": "everything in the prompt", "search": "Search", "lookup": "looks it up",
        "picks": "with Haiku's picks"}
EXAMPLE = "t.wau_week_16_nov"  # one release note decides this one


def finding() -> dict | None:
    """The test set: ways of finding the context when it doesn't fit, from the pre-registered analysis."""
    path = ROOT / "eval" / "test" / "analysis.json"
    if not path.exists():
        return None
    res, plan = json.loads(path.read_text()), P.plan()
    rows = []
    for cid in FINDING:
        c, (_, way, size) = res["cells"][cid], cid.split("-")
        rows.append({"id": cid, "label": f"{c['model'].capitalize()}, {WAYS[way]}", "way": way, "size": size,
                     "items": ITEMS[size], "usable": c["usable"]["rate"], "wrong": c["confidently_wrong"]["rate"],
                     "cpu": c["cost_per_usable"], "month": c["cost"] / c["runs"] * 10_000, "recall": c["recall"],
                     "median": c["median_s"], "p95": c["p95_s"], "failed": len(c["failed"])})
    comparisons = [{"set": c["set"], "x": c["x"], "y": c["y"], "verdict": c["verdict"],
                    "m": {m["key"]: {k: m[k] for k in ("scale", "effect", "lo", "hi")} for m in c["measures"]},
                    "exact": {k: {"n": v["questions"], "worse": len(v["worse"]), "upper": v["worse_share_upper"]}
                              for k, v in c["exact"].items()}}
                   for c in res["comparisons"] if c["set"] in ("H1", "H2", "H3", "H2_same_facts")]
    q = next(q for q in Q.load("test") if q["id"] == EXAMPLE)
    truth = q["gold"]["values"][0]["value"]
    runs = [r for rs in P.load(plan, "graded.jsonl").values() for r in P.first(rs) if r["question_id"] == EXAMPLE]
    note = {i for i in runs[0]["context"]["required"] if i.startswith("doc.")}
    read = [r for r in runs if note <= set(r["context"]["reached"])]
    missed = [r for r in runs if r not in read]
    said = Counter(n["got"] for r in missed for n in r["grade"]["numeric"] if n["ok"] is False)
    return {"rows": rows, "comparisons": comparisons, "margins": plan["statistics"]["noninferiority"],
            "questions": plan["questions"]["count"],
            "same_facts": next(c["questions"] for c in res["comparisons"] if c["set"] == "H2_same_facts"), "h4": {k: v["confidently_wrong"] for k, v in res["H4"].items()},
            "example": {"text": q["text"], "truth": truth, "said": said.most_common(1)[0][0],
                        "read": len(read), "read_ok": sum(map(P.usable, read)),
                        "missed": len(missed), "missed_wrong": sum(map(P.wrong, missed)),
                        "absent": sum(r["condition"]["size"] == "small" for r in missed)}}


def build(tag: str, split: str = "dev", preview: str | None = None) -> Path:
    out = ROOT / "eval" / "results" / tag
    graded = [json.loads(line) for line in (out / "graded.jsonl").read_text().splitlines()]
    results = json.loads((out / "results.json").read_text())
    qs = Q.load(split)
    planted = Q.planted()
    who = {k: v["asker"][0].lower() + v["asker"][1:] for k, v in personas().items()}
    gold_by_q = {q["id"]: {g["key"]: g for p in ("values", "alternatives") for g in q["gold"][p]} for q in qs}
    harness = sorted({r["config"]["harness"] for r in graded})
    if preview is None and any("0.0.0" in h or h == "replay" for h in harness):
        preview = "Preview built from a test run with a stand-in model. These are not results."

    runs = defaultdict(lambda: defaultdict(list))
    for r in sorted(graded, key=lambda r: r["repeat"]):
        cond = f"{r['condition']['layer']}-{r['condition']['strategy']}"
        g, a = r["grade"], r["answer"] or {}
        nums = []
        for n in g.get("numeric", []):
            gd = gold_by_q[r["question_id"]][n["key"]]
            if n["got"] is None and not (n["required"] and n["part"] == "values"):
                continue
            u = unit(gd)
            nums.append({"label": gd["label"], "got": n["got"], "gotText": fmt(n["got"], u), "goldText": fmt(n["gold"], u), "ok": n["ok"]})
        runs[r["question_id"]][cond].append({
            "r": r["repeat"], "outcome": g["outcome"], "label": label(g["outcome"], a.get("status")),
            "error": r["error"], "text": a.get("answer_text", ""),
            "caveats": [c["text"] + (f" ({c['issue_id']})" if c.get("issue_id") else "") for c in a.get("caveats", [])],
            "ctx": a.get("context_ids", []), "sql": a.get("sql", []), "clar": a.get("clarification"),
            "numeric": nums, "calls": r["sql_calls"], "t": r["latency_ms"]["total"] / 1000,
            "unwarned": [e for e, w in zip((g.get("caveat_check") or {}).get("errors", []),
                                           (g.get("caveat_check") or {}).get("warned", [])) if not w],
            "cost": r["cost_usd"]["api_equivalent"]})

    summary = {}
    for c in CONDITIONS:
        s = results["summary"].get(c["id"])
        if not s:
            continue
        rs = [r for r in graded if f"{r['condition']['layer']}-{r['condition']['strategy']}" == c["id"]]
        scored = [r for r in rs if r["grade"]["outcome"] != "error"]
        o = s["outcomes"]
        n = max(len(scored), 1)
        ok = o["correct"] + o["right_call"]
        bad = o["confidently_wrong"]
        tok = statistics.mean(prompt_tokens(r) for r in rs)
        cost_all = sum(r["cost_usd"]["api_equivalent"] for r in rs)
        loose = s.get("outcomes_any_caveat", o)
        summary[c["id"]] = {"n": len(scored), "errors": o["error"], "ok": pct(ok / n), "bad": pct(bad / n),
                            "flag": 100 - pct(ok / n) - pct(bad / n), "n_bad": bad, "n_ok": ok,
                            "bad_any": pct(loose["confidently_wrong"] / n),
                            "tokens": f"{tok / 1000:.1f}K", "cost": s["cost_answer_mean"] or 0,
                            "cpr": cost_all / ok if ok else None,
                            "turns": statistics.mean(r["turns"] or 0 for r in rs),
                            "sql": s["sql_calls_mean"] or 0, "t": s["latency_s_median"] or 0}

    kinds = []
    for k in KIND_ORDER:
        cells = {}
        for c in CONDITIONS:
            st = results["by_kind"].get(k, {}).get(c["id"])
            if not st:
                continue
            scored = st["runs"] - st["outcomes"]["error"]
            if not scored:
                continue
            o = st["outcomes"]
            cells[c["id"]] = {"good": pct(sum(o.get(x, 0) for x in GOOD) / scored),
                              "rest": [{"outcome": x, "text": t, "pct": pct(o[x] / scored)} for x, t in REST.items() if o.get(x)]}
        kinds.append({"kind": k, "label": KIND_LABELS[k], "n": sum(1 for q in qs if q["kind"] == k), "cells": cells})

    questions = []
    for q in sorted(qs, key=lambda q: (KIND_ORDER.index(q["kind"]), q["id"])):
        if q["id"] not in runs:
            continue
        key = [f"{g['label']}: {fmt(g['value'], unit(g))}" for g in q["gold"]["values"]]
        key += [f"{g['label']}: {fmt(g['value'], unit(g))}" for g in q["gold"]["alternatives"]]
        e = q["expected"]
        behavior = (BEHAVIOR[e["raw"]].capitalize() + "." if e["raw"] == e["modeled"] else
                    f"Raw data: {BEHAVIOR[e['raw']]}. Modeled data: {BEHAVIOR[e['modeled']]}.")
        questions.append({"id": q["id"], "text": q["text"], "who": who[q["persona"]], "kind": q["kind"],
                          "kindLabel": KIND_LABELS[q["kind"]], "key": key, "behavior": behavior,
                          "trap": [planted[p]["title"] for p in q.get("planted_issues", [])],
                          "must": q["rubric"]["required"], "mustNot": q["rubric"]["forbidden"],
                          "runs": runs[q["id"]]})

    data = {"tag": tag, "preview": preview, "generated": results["generated"][:10], "harness": ", ".join(harness),
            "answer_model": results["answer_model"]["model"], "effort": results["answer_model"]["effort"],
            "conditions": [c for c in CONDITIONS if c["id"] in summary], "summary": summary, "kinds": kinds,
            "questions": questions, "company": COMPANY, "story": story(graded, qs, summary, planted),
            "stats": ST.compare(graded, CONDITIONS[0]["id"], CONDITIONS[1]["id"]) if len(summary) == 2 else None,
            "screen": screen(tag, {q["id"]: q["text"] for q in qs}),
            "compare": compare(tag),
            "finding": finding(),
            "issues": [{"title": i["title"], "description": i["description"]} for k, i in planted.items()
                       if k.startswith("pi.") or any(k in q.get("planted_issues", []) for q in qs)],
            "counts": {"questions": len(questions), "repeats": max(r["repeat"] for r in graded)}}
    (SITE / "data").mkdir(parents=True, exist_ok=True)
    (SITE / "data" / f"{tag}.json").write_text(json.dumps(data, indent=1))
    page = (SITE / "template.html").read_text()
    page = page.replace("__DATA__", json.dumps(data).replace("</", "<\\/")).replace("__APP__", (SITE / "app.js").read_text())
    path = SITE / "index.html"
    path.write_text(page)
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--split", default="dev")
    a = ap.parse_args()
    print(build(a.tag, a.split).relative_to(ROOT))

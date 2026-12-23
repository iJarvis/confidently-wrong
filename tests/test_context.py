"""The ways of finding context (docs/13, step 4): search, packing, recall, and that published runs are untouched."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from cw.analyst import answer, pack, prompt, route, search

ROOT = Path(__file__).resolve().parents[1]


def item(id, type="doc", text="", label=None, severity=None):
    return {"id": id, "type": type, "label": label or id, "summary": text, "severity": severity, "access": ["all_staff"]}


def test_tokenize_keeps_compound_names_and_their_parts():
    toks = search.tokenize("fct_payments and analytics SDK 4.1.0 refunds")
    assert {"fct_payment", "fct", "payment", "analytic", "sdk", "4.1.0", "refund"} <= set(toks)
    assert "and" not in toks


def test_search_ranks_by_bm25_and_breaks_ties_by_id():
    items = [item("doc.b", text="refunds refunds november"), item("doc.a", text="refunds refunds november"),
             item("doc.c", text="weekly actives"), item("doc.d", label="Refund policy", text="policy")]
    ix = search.Index.from_items(items, "x")
    hits = [i for i, _ in ix.search("refunds in November", 10)]
    assert hits[:2] == ["doc.a", "doc.b"] and "doc.c" not in hits
    assert [i for i, _ in ix.search("refunds", 10, allowed={"doc.b", "doc.d"})] == ["doc.d", "doc.b"]
    assert ix.search("refunds", 10) == search.Index(ix.data()).search("refunds", 10)


def test_pack_fills_by_tier_skips_what_doesnt_fit_and_lists_it():
    items = {i["id"]: i for i in [
        item("doc.big", text="x" * 900), item("metric.m", "metric", "y" * 90), item("issue.lo", "issue", "z" * 90),
        item("issue.hi", "issue", "z" * 90, severity="high"), item("doc.small", text="w" * 30)]}
    room = sum(len(pack.block(items[i])) for i in ("metric.m", "issue.hi")) + 10  # the two, not a third
    out = pack.pack(["doc.big", "doc.small", "issue.lo", "metric.m", "issue.hi", "doc.unknown"], items,
                    budget=room, menu_budget=100, chars_per_token=1)
    assert [p["id"] for p in out["packed"]] == ["metric.m", "issue.hi"]
    assert out["menu"] == ["doc.big", "doc.small", "issue.lo"]  # rank order, never cut
    assert out["tokens_packed"] <= room and out["dropped"] == []


def test_recall_counts_packed_and_fetched_as_reached():
    calls = [{"tool": "search_context", "results": ["doc.c", "doc.d"]}, {"tool": "fetch_context", "id": "doc.b"},
             {"tool": "fetch_context", "id": "doc.x", "error": "No context item"}]
    r = route.recall(["doc.a", "doc.b", "doc.c", "doc.e"], ["doc.a"], ["doc.e"], calls)
    assert r["reached"] == ["doc.a", "doc.b"] and r["recall"] == 0.5
    assert r["shown"] == ["doc.a", "doc.b", "doc.c", "doc.e"] and r["recall_shown"] == 1.0
    assert route.recall([], [], [], [])["recall"] is None


def test_published_runs_keep_their_keys():
    """M1 and the screens replay from the cache only if their data hash, prompts and run ids are unchanged."""
    assert answer.data_hash() == "sha256:3a01c20934a85fe9"
    assert answer.data_hash("v2", "medium") != answer.data_hash()
    assert answer.run_id("q.x", "raw", "none", 2) == "q.x-raw-none-r2"
    assert answer.run_id("q.x", "modeled", "search", 1, "large", "v2") == "q.x-v2-modeled-search-large-r1"
    path, ids = prompt.render("modeled", "everything", "growth_pm")
    assert path.name == "modeled-everything-growth_pm.md" and len(ids) == 45


def test_every_strategy_runs_with_the_stand_in_cli(tmp_path):
    tag = "pytest-context"
    out = ROOT / "eval" / "results" / tag
    shutil.rmtree(out, ignore_errors=True)
    env = {**os.environ, "CW_CLAUDE_BIN": str(ROOT / "tests" / "fake_claude"), "CW_CACHE_DIR": str(tmp_path)}
    conds = "modeled-none,modeled-search-medium,modeled-picks-medium,modeled-lookup-medium"
    subprocess.run([sys.executable, "-m", "cw.bench.run", "--tag", tag, "--split", "test", "--repeats", "1",
                    "--questions", "t.wau_week_16_nov", "--conditions", conds], cwd=ROOT, env=env, check=True,
                   capture_output=True, text=True)
    runs = {r["condition"]["strategy"]: r for r in map(json.loads, (out / "runs.jsonl").read_text().splitlines())}
    shutil.rmtree(out)
    assert set(runs) == {"none", "search", "picks", "lookup"} and all(r["error"] is None for r in runs.values())
    assert all(r["condition"]["world"] == "v2" for r in runs.values())
    assert runs["none"]["context"]["recall"] == 0
    assert runs["search"]["route"]["packed"] and runs["search"]["condition"]["budget"] == 16000
    assert runs["picks"]["route"]["picks"]["returned"] == 5 and runs["picks"]["cost_usd"]["routing"] > 0
    lookup = runs["lookup"]
    assert [c["tool"] for c in lookup["tool_calls"]] == ["search_context", "fetch_context", "run_sql"]
    assert lookup["tool_calls"][0]["results"] and lookup["context"]["searches"] == 1


def test_collapse_keeps_same_title_items_that_say_different_things():
    from cw.analyst import pack
    base = "the weekly actives count comes from fct_activity_weekly and counts each user once a week"
    items = {
        "a": {"id": "a", "label": "#data: how do I count weekly actives? (3 Mar, Sam, open)", "summary": base},
        "b": {"id": "b", "label": "#data: how do I count weekly actives? (9 Apr, Ana, closed)", "summary": base + " ok"},
        "c": {"id": "c", "label": "#data: how do I count weekly actives? (1 May, Lee, open)",
              "summary": "use the old tracker table, it double counts september but that is fine for now"},
        "d": {"id": "d", "label": "Holiday schedule (2 Jan)", "summary": base},
    }
    assert pack.collapse(["b", "a", "c", "d"], items) == ["b", "c", "d"]


def test_rank_fusion_rewards_items_both_rankings_agree_on():
    from cw.analyst import search
    fused = search.fuse([["a", "b", "c"], ["c", "a", "d"]], k=4)
    assert [i for i, _ in fused] == ["a", "c", "b", "d"]
    assert search.fuse([["x", "y"], ["y", "x"]], k=2) == search.fuse([["y", "x"], ["x", "y"]], k=2)  # ties by id

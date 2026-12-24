"""The pre-registered analysis: its verdict rules, its handling of failed runs, and its check against the plan."""

import random

from cw.bench import prereg as P
from cw.bench import questions as Q

PLAN = P.plan()
QIDS = [q["id"] for q in Q.load("test")]


def run(cell: dict, q: str, repeat: int = 1, outcome: str = "correct", recall: float | None = 1.0) -> dict:
    layer, strategy, size = (cell["condition"].split("-") + ["small"])[:3]
    m = PLAN["models"][cell["model"]]
    return {"run_id": f"{q}-{cell['id']}-r{repeat}", "question_id": q, "repeat": repeat,
            "condition": {"layer": layer, "strategy": strategy, "size": size, "world": "v2"},
            "config": {"answer_model": m["model"], "effort": m["effort"], "prompt": "v1",
                       "harness": "claude-code@2.1.341", "data_hash": PLAN["frozen"]["data_hash"][size],
                       "context_code": PLAN["frozen"]["context_code"]},
            "context": {"recall": recall, "recall_shown": recall}, "route": {"tokens_prompt": 1000},
            "tool_calls": [], "sql_calls": 1, "usage": {}, "error": "timeout" if outcome == "error" else None,
            "cost_usd": {"api_equivalent": 0.01, "routing": 0.0}, "latency_ms": {"total": 1000},
            "grade": {"outcome": outcome}}


def full_grid(pick=lambda cell, q: "correct") -> dict[str, list[dict]]:
    rep, cells = PLAN["repeat_check"], {}
    for c in PLAN["cells"]:
        cells[c["id"]] = [run(c, q, outcome=pick(c, q)) for q in QIDS]
        if c["id"] in rep["cells"]:
            cells[c["id"]] += [run(c, q, n, pick(c, q)) for q in rep["questions"] for n in (2, 3)]
    return cells


def measures(u: tuple, w: tuple, c: tuple = (-0.5, -0.2)) -> dict:
    return {k: {"lo": v[0], "hi": v[1]} for k, v in (("right", u), ("confidently_wrong", w), ("cost_per_right", c))}


def test_verdicts_follow_the_plan():
    margins = (0.10, 0.05)
    assert P.decide("H1", measures((-0.09, 0.02), (-0.02, 0.04)), margins) == "holds"
    assert P.decide("H1", measures((-0.09, 0.02), (-0.02, 0.04), (-0.5, 0.1)), margins) == "inconclusive"
    assert P.decide("H2", measures((-0.09, 0.02), (-0.02, 0.04), (-0.5, 0.1)), margins) == "holds"
    assert P.decide("H2", measures((-0.10, 0.02), (-0.02, 0.04)), margins) == "inconclusive"
    assert P.decide("H2", measures((-0.30, -0.11), (0.0, 0.10)), margins) == "worse"
    assert P.decide("H2", measures((-0.05, 0.05), (0.06, 0.10)), margins) == "worse"
    assert P.decide("H3", measures((0.01, 0.2), (0, 0)), margins) == "clear"
    assert P.decide("H3", measures((-0.2, -0.01), (0, 0)), margins) == "clear"
    assert P.decide("H3", measures((0.0, 0.2), (0, 0)), margins) == "inconclusive"


def test_a_failed_run_is_neither_a_win_nor_a_loss():
    c = PLAN["cells"][0]
    x = [run(c, "a", outcome="error"), run(c, "b", outcome="confidently_wrong"), run(c, "c"), run(c, "d")]
    y = [run(c, "a"), run(c, "b"), run(c, "c", outcome="error"), run(c, "d", outcome="refused")]
    e = P.exact(x, y, P.usable, True, 0.10)
    assert (e["questions"], e["worse"], e["better"]) == (2, ["b"], ["d"])
    w = P.exact(x, y, P.wrong, False, 0.05)
    assert (w["worse"], w["better"]) == (["b"], [])


def test_check_accepts_the_plan_and_names_every_departure():
    cells = full_grid()
    assert sum(map(len, cells.values())) == 840
    assert P.check(PLAN, cells, QIDS) == []
    cells["H-none-small"][0]["config"]["harness"] = "claude-code@2.1.400"
    cells["O-search-large"].pop()
    found = P.check(PLAN, cells, QIDS)
    assert len(found) == 2 and "version is" in found[0] and "1 runs missing" in found[1]


def test_comparison_is_the_first_cell_minus_the_second_and_uses_run_1_only(monkeypatch):
    monkeypatch.setattr(P.ST, "N_PERM", 200)
    monkeypatch.setattr(P.ST, "compare_runs", lambda a, b, x, y, f=P.ST.compare_runs: f(a, b, x, y, n_boot=300))
    rng = random.Random(1)
    bad = set(rng.sample(QIDS, 20))
    cells = full_grid(lambda c, q: "confidently_wrong" if c["id"] == "H-none-small" and q in bad else "correct")
    for r in cells["H-none-small"]:
        if r["repeat"] > 1:
            r["grade"]["outcome"] = "refused"
    x, y = P.first(cells["H-everything-small"]), P.first(cells["H-none-small"])
    c = P.compare(("secondary", "H-everything-small", "H-none-small", x, y, (0.10, 0.05)))
    m = {r["key"]: r for r in c["measures"]}
    assert round(m["right"]["effect"], 4) == round(20 / 60, 4)
    assert round(m["confidently_wrong"]["effect"], 4) == round(-20 / 60, 4)
    assert len(c["exact"]["usable"]["better"]) == 20 and "verdict" not in c


def test_recall_groups_leave_out_failed_runs_and_other_strategies():
    c = next(c for c in PLAN["cells"] if c["id"] == "H-search-large")
    none = PLAN["cells"][0]
    cells = {"H-search-large": [run(c, "a", outcome="confidently_wrong", recall=0.5), run(c, "b"),
                                run(c, "c", outcome="error", recall=0.5), run(c, "d", recall=None),
                                run(c, "a", 2, "confidently_wrong", 0.5)],
             "H-none-small": [run(none, "a", outcome="confidently_wrong", recall=0.0)]}
    got = P.h4(cells)
    assert got["below_1"]["confidently_wrong"] == {"n": 1, "k": 1, "rate": 1.0}
    assert got["full"]["confidently_wrong"]["n"] == 1 and got["nothing_required"]["usable"]["k"] == 1


def test_the_added_h2_check_leaves_out_exactly_the_questions_small_cannot_support():
    qs = Q.load("test")
    left_out = set(QIDS) - P.at_small(qs, "modeled")
    assert len(left_out) == 14
    assert set(PLAN["hypotheses"]["H5"]["questions"]) <= left_out

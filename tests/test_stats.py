import math

from cw.bench import stats

A, B = "raw-none", "modeled-everything"


def run(qid, cond, outcome, repeat=1, cost=0.1, sql=3, t=20.0):
    layer, strategy = cond.split("-")
    return {"question_id": qid, "repeat": repeat, "condition": {"layer": layer, "strategy": strategy},
            "grade": {"outcome": outcome}, "cost_usd": {"api_equivalent": cost}, "sql_calls": sql,
            "latency_ms": {"total": t * 1000}}


def grid(outcomes_a, outcomes_b, repeats=1, **kw):
    """One question per pair of outcomes; every repeat of a question gets the same outcome."""
    rows = []
    for i, (oa, ob) in enumerate(zip(outcomes_a, outcomes_b)):
        for r in range(1, repeats + 1):
            rows += [run(f"q{i:02}", A, oa, r, **kw), run(f"q{i:02}", B, ob, r, **kw)]
    return rows


def measure(res, key):
    return next(m for m in res["measures"] if m["key"] == key)


def test_identical_setups_are_inconclusive():
    res = stats.compare(grid(["correct", "flagged_wrong"] * 5, ["correct", "flagged_wrong"] * 5), A, B, n_boot=500)
    m = measure(res, "right")
    assert m["effect"] == 0 and m["p"] == 1.0
    assert m["verdict"] == "inconclusive" and m["questions_needed"] is None
    assert (m["wins"], m["losses"], m["ties"]) == (0, 0, 10)


def test_better_on_every_question_is_clear():
    res = stats.compare(grid(["flagged_wrong"] * 12, ["correct"] * 12), A, B, n_boot=500)
    m = measure(res, "right")
    assert m["effect"] == 1.0 and m["lo"] > 0 and m["verdict"] == "better"
    assert m["p_method"] == "exact" and math.isclose(m["p"], 2 / 2 ** 12)


def test_cost_per_right_answer_is_undefined_with_no_right_answers():
    res = stats.compare(grid(["flagged_wrong"] * 6, ["correct"] * 6), A, B, n_boot=200)
    m = measure(res, "cost_per_right")
    assert m["a"] is None and m["verdict"] == "undefined"


def test_lower_is_better_for_confidently_wrong():
    res = stats.compare(grid(["confidently_wrong"] * 10, ["correct"] * 10), A, B, n_boot=500)
    m = measure(res, "confidently_wrong")
    assert m["effect"] == -1.0 and m["verdict"] == "better" and m["wins"] == 10


def test_exact_swap_test_counts_only_questions_that_differ():
    # Two questions differ (both in favour of B), eight are tied: 4 equally likely swaps, 2 as extreme.
    res = stats.compare(grid(["confidently_wrong"] * 2 + ["correct"] * 8, ["correct"] * 10), A, B, n_boot=500)
    m = measure(res, "confidently_wrong")
    assert m["p_method"] == "exact" and m["p"] == 0.5
    assert m["verdict"] == "inconclusive"  # the interval reaches zero when neither question is drawn


def test_repeats_that_agree_add_no_information():
    a, b = ["correct", "flagged_wrong", "correct", "flagged_wrong"] * 3, ["correct"] * 12
    once = measure(stats.compare(grid(a, b, repeats=1), A, B, n_boot=2000), "right")
    thrice = measure(stats.compare(grid(a, b, repeats=3), A, B, n_boot=2000), "right")
    assert (once["lo"], once["hi"]) == (thrice["lo"], thrice["hi"])
    # Treating the repeats as independent runs makes the interval look narrower than it is.
    naive = thrice["if_runs_independent"]
    assert naive["hi"] - naive["lo"] < thrice["hi"] - thrice["lo"]


def test_cost_per_right_answer_is_relative():
    rows = grid(["correct"] * 10, ["correct"] * 10)
    for r in rows:
        if r["condition"]["layer"] == "modeled":
            r["cost_usd"]["api_equivalent"] = 0.05
    m = measure(stats.compare(rows, A, B, n_boot=500), "cost_per_right")
    assert math.isclose(m["effect"], -0.5) and m["verdict"] == "better"


def test_failed_runs_are_left_out_of_rates_but_cost_money():
    rows = grid(["correct", "error"], ["correct", "correct"])
    res = stats.compare(rows, A, B, n_boot=200)
    assert measure(res, "right")["a"] == 1.0
    assert math.isclose(measure(res, "cost_per_question")["a"], 0.1)

from cw.bench import screen

PLAN = {"primary": "right", "margin_points": 10, "guard": "confidently_wrong", "guard_margin_points": 5}


def cmp(right, cw):
    return {"measures": [{"key": "right", "lo": right[0], "hi": right[1]},
                         {"key": "confidently_wrong", "lo": cw[0], "hi": cw[1]}]}


def test_non_inferior_needs_both_margins():
    assert screen.decide(cmp((-0.05, 0.05), (0, 0)), PLAN)["verdict"] == "non-inferior"
    assert screen.decide(cmp((-0.12, 0.05), (0, 0)), PLAN)["verdict"] == "inconclusive"
    assert screen.decide(cmp((-0.05, 0.05), (0, 0.10)), PLAN)["verdict"] == "inconclusive"


def test_worse_when_an_interval_clears_its_margin():
    assert screen.decide(cmp((-0.30, -0.15), (0, 0)), PLAN)["verdict"] == "worse"
    assert screen.decide(cmp((-0.05, 0.05), (0.10, 0.20)), PLAN)["verdict"] == "worse"


def test_margin_is_strict():
    # Exactly at the margin is not inside it.
    assert screen.decide(cmp((-0.10, 0.0), (0, 0)), PLAN)["verdict"] == "inconclusive"


def test_frontier_drops_dominated_configs():
    pts = {"a": {"right": 0.9, "cost_per_question": 0.05}, "b": {"right": 0.85, "cost_per_question": 0.01},
           "c": {"right": 0.8, "cost_per_question": 0.02}, "d": {"right": 0.9, "cost_per_question": 0.06}}
    assert screen.frontier(pts) == ["a", "b"]


def test_p95_is_nearest_rank():
    assert screen.p95(list(range(1, 21))) == 19
    assert screen.p95([5.0]) == 5.0


def test_exact_bound_matches_the_closed_form():
    # With none lost, the one-sided 97.5% bound is 1 - 0.025 ** (1 / n).
    assert abs(screen.binom_upper(0, 20) - (1 - 0.025 ** (1 / 20))) < 1e-9
    assert screen.binom_upper(20, 20) == 1.0
    assert screen.binom_upper(1, 20) > screen.binom_upper(0, 20)


def test_a_tie_on_every_question_is_not_proof_at_20_questions():
    c = {"questions": 20, "measures": [{"key": "right", "losses": 0}]}
    ex = screen.exact_check(c, PLAN)
    assert not ex["within_margin"] and round(ex["worse_share_upper"], 3) == 0.168
    assert ex["questions_needed_same_losses"] == 36

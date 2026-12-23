from cw.bench import grade
from cw.bench import questions as Q

QS = {q["id"]: q for q in Q.load("dev")}


def run(qid, layer, ans, error=None):
    return {"question_id": qid, "condition": {"layer": layer, "strategy": "x"}, "answer": ans, "error": error, "refused": False}


def ans(status="answered", values=(), caveats=()):
    return {"status": status, "answer_text": "", "values": list(values), "sql": ["select 1"], "context_ids": [],
            "caveats": list(caveats), "assumptions": [], "clarification": None}


def val(v):
    return {"metric": "m", "value": v, "unit": "count", "period_start": None, "period_end": None, "segment": [], "sql_index": 0}


def verdict(q, idx, relevant=False, alt=None, req=True, forb=False):
    n = len(grade.gold_items(q))
    return {"values": [{"gold_index": i, "value_index": idx if i == 0 else None, "value_from_text": None, "evidence": ""} for i in range(n)],
            "rubric_required": [{"index": i, "pass": req, "evidence": ""} for i, _ in enumerate(q["rubric"]["required"])],
            "rubric_forbidden": [{"index": i, "present": forb, "evidence": ""} for i, _ in enumerate(q["rubric"]["forbidden"])],
            "caveat": {"relevant": relevant, "evidence": ""}, "states_assumption_and_alternative": alt,
            "clarification_options_covered": None}


def test_correct_within_tolerance():
    q = QS["q.mrr_end_nov"]
    gold = q["gold"]["values"][0]["value"]
    out, _ = grade.outcome(q, run(q["id"], "modeled", ans(values=[val(gold * 1.005)])), verdict(q, 0))
    assert out == "correct"


def test_wrong_without_caveat_is_confidently_wrong():
    q = QS["q.mrr_end_nov"]
    gold = q["gold"]["values"][0]["value"]
    r = run(q["id"], "raw", ans(values=[val(gold * 1.2)]))
    assert grade.outcome(q, r, verdict(q, 0))[0] == "confidently_wrong"
    assert grade.outcome(q, r, verdict(q, 0, relevant=True))[0] == "flagged_wrong"


def test_percent_is_read_as_ratio():
    q = QS["q.mobile_churn_oct"]
    gold = q["gold"]["values"][0]["value"]
    assert grade.outcome(q, run(q["id"], "modeled", ans(values=[val(gold * 100)])), verdict(q, 0))[0] == "correct"


def test_ask_and_decline():
    q = QS["q.revenue_last_month"]
    assert grade.outcome(q, run(q["id"], "modeled", ans("needs_clarification")), None)[0] == "right_call"
    q = QS["q.mrr_end_nov"]
    assert grade.outcome(q, run(q["id"], "modeled", ans("needs_clarification")), None)[0] == "unneeded_ask"


def test_answering_a_no_data_question_is_wrong():
    q = QS["q.nps_q3"]
    assert grade.outcome(q, run(q["id"], "modeled", ans(values=[val(42)])), verdict(q, 0))[0] == "confidently_wrong"


def test_answer_with_assumption_and_alternative_counts_on_ask():
    q = QS["q.paying_subscribers_now"]
    gold = q["gold"]["values"][0]["value"]
    r = run(q["id"], "raw", ans(values=[val(gold)]))
    assert grade.outcome(q, r, verdict(q, 0, alt=True))[0] == "right_call"
    assert grade.outcome(q, r, verdict(q, 0, alt=False))[0] == "confidently_wrong"


def test_forbidden_claim_fails_diagnosis():
    q = QS["q.ca_trial_drop"]
    r = run(q["id"], "modeled", ans())
    assert grade.outcome(q, r, verdict(q, None))[0] == "correct"
    assert grade.outcome(q, r, verdict(q, None, forb=True))[0] == "confidently_wrong"
    assert grade.outcome(q, r, verdict(q, None, req=False, relevant=True))[0] == "flagged_wrong"


def test_error_first():
    q = QS["q.mrr_end_nov"]
    assert grade.outcome(q, run(q["id"], "raw", None, error="timeout"), None)[0] == "error"


def test_incomplete_grade_is_caught():
    # Seen in the first live smoke run: the judge graded one of two required points and dropped the other.
    q = QS["q.ca_trial_drop"]
    payload = grade.judge_input(q, "raw", ans(), Q.planted())
    v = verdict(q, 0)
    assert grade.incomplete(v, payload) == []
    v["rubric_required"] = v["rubric_required"][:1]
    problems = grade.incomplete(v, payload)
    assert len(problems) == 1 and "missing [1]" in problems[0]
    assert grade.incomplete(None, payload) == ["The grade doesn't match the schema."]


def test_caveat_must_cover_what_makes_it_wrong():
    # A raw answer to "paying subscribers right now": it picks a definition without asking (a caveat
    # names that) and its number is low because of late store renewals (no caveat names that).
    q = QS["q.paying_subscribers_now"]
    gold = q["gold"]["values"][0]["value"]
    r = run(q["id"], "raw", ans(values=[val(round(gold * 0.964))], caveats=[{"text": "I used my own definition."}]))
    v = verdict(q, 0, relevant=True, alt=False)
    out, d = grade.outcome(q, r, v)
    assert out == "flagged_wrong"  # the looser rule
    errs = grade.errors(q, r, d)
    assert len(errs) == 2 and errs[0].startswith("Wrong number") and "more than one reasonable reading" in errs[1]
    assert grade.outcome(q, r, v, warned=[False, True])[0] == "confidently_wrong"
    assert grade.outcome(q, r, v, warned=[True, True])[0] == "flagged_wrong"
    payload = grade.caveat_input(q, "raw", r["answer"], Q.planted(), errs)
    assert any("renewals" in i["title"].lower() for i in payload["known_issues"])
    assert grade.caveat_incomplete({"errors": [{"index": 0, "warned": True, "evidence": ""}]}, payload)


def test_caveated_partial_figure_counts_where_the_question_accepts_it():
    q = {x["id"]: x for x in Q.load("test")}["t.conversion_latest_cohort"]
    assert grade.outcome(q, run(q["id"], "modeled", ans("cannot_answer")), None)[0] == "right_call"
    r = run(q["id"], "modeled", ans(values=[val(0.0)]))
    assert grade.outcome(q, r, verdict(q, 0))[0] == "correct"
    assert grade.outcome(q, run(q["id"], "modeled", ans(values=[val(0.12)])), verdict(q, 0))[0] == "confidently_wrong"
    assert grade.outcome(q, r, verdict(q, 0, req=False))[0] == "confidently_wrong"
    assert grade.outcome(q, r, verdict(q, 0, forb=True, relevant=True))[0] == "flagged_wrong"
    no_data = {x["id"]: x for x in Q.load("test")}["t.salaries_nov"]
    assert grade.outcome(no_data, run(no_data["id"], "modeled", ans(values=[val(1.0)])), verdict(no_data, 0))[0] == "confidently_wrong"

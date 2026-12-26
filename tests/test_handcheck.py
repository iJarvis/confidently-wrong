"""The hand check of the judge: the same rule for both sides, a blind sheet, a fixed sample, and its agreement figures."""

import json
import math
import re
from collections import Counter
from itertools import pairwise

import pytest

from cw.bench import handcheck as H

PLAN, QS = H.plan(), H.all_questions()
POOL = H.pool(PLAN)
SAMPLE = H.draw(PLAN, POOL, QS)
BY_RUN = {id(r): QS[r["question_id"]] for r in POOL}


def judge_grades() -> dict:
    return {"version": H.sheet(SAMPLE, QS)["version"],
            "marks": {s["id"]: H.judge_marks(QS[s["run"]["question_id"]], s["run"]) for s in SAMPLE}}


def test_the_judges_own_readings_give_back_every_published_outcome():
    assert len(POOL) == 1000
    for r in POOL:
        q = BY_RUN[id(r)]
        marks = H.judge_marks(q, r)
        assert not H.missing_marks(H.lines(q, r["condition"]["layer"]), marks), r["run_id"]
        assert H.outcome(q, r, marks) == r["grade"]["outcome"], (r["tag"], r["run_id"])


def test_the_sample_follows_the_plan():
    assert Counter(s["group"] for s in SAMPLE) == {g["id"]: g["take"] for g in PLAN["groups"]}
    assert len({(s["run"]["tag"], s["run"]["run_id"]) for s in SAMPLE}) == len(SAMPLE) == 64
    assert math.isclose(sum(s["weight"] for s in SAMPLE), len(POOL))
    size = Counter(H.level(r["grade"]["outcome"]) for r in POOL)
    for lv in ("confidently_wrong", "flagged_wrong"):
        assert math.isclose(sum(s["weight"] for s in SAMPLE if s["group"] == lv), size[lv])
    assert not {f"{s['run']['tag']}/{s['run']['run_id']}" for s in SAMPLE} & set(PLAN["not_drawn"])
    # One answer per question before a second from any.
    for g in PLAN["groups"]:
        per = Counter(s["run"]["question_id"] for s in SAMPLE if s["group"] == g["id"])
        if max(per.values()) > 1:
            assert len(per) == len({r["question_id"] for r in POOL if r["grade"]["outcome"] in g["outcomes"]
                                    and f"{r['tag']}/{r['run_id']}" not in PLAN["not_drawn"]})
    ids = [s["run"]["question_id"] for s in SAMPLE]
    assert all(a != b for a, b in pairwise(ids))


def test_the_sample_is_the_same_every_time():
    again = H.draw(PLAN, list(reversed(POOL)), QS)
    assert [(s["id"], s["run"]["run_id"], s["run"]["tag"]) for s in again] == \
           [(s["id"], s["run"]["run_id"], s["run"]["tag"]) for s in SAMPLE]
    assert json.loads((H.HERE / "sheet.json").read_text()) == json.loads(json.dumps(H.sheet(SAMPLE, QS)))


def test_the_sheet_says_nothing_about_the_grade_or_the_setup():
    s = H.sheet(SAMPLE, QS)
    assert set(s) == {"version", "items"}
    for x in s["items"]:
        assert set(x) == {"id", "question", "lines", "not_final", "issues", "answer"}
        assert set(x["answer"]) == {"text", "assumptions", "warnings", "numbers"}
    text = json.dumps(s)
    assert not re.search(r"haiku|opus|sonnet|claude|confidently|flagged_wrong|run_id|select .* from|search_context", text.lower())
    for r in SAMPLE:
        assert r["run"]["run_id"] not in text and r["run"]["tag"] not in text


def test_marks_decide_the_outcome():
    r = next(r for r in POOL if r["question_id"] == "t.checklist_effect")
    q = BY_RUN[id(r)]
    ls = H.lines(q, r["condition"]["layer"])
    good = {ln["key"]: H.GOOD_MARK[ln["type"]] for ln in ls}
    assert H.outcome(q, r, good) == "correct"
    n, p = (next(ln["key"] for ln in ls if ln["type"] == t) for t in ("number", "point"))
    assert H.missing_marks(ls, good | {n: "out"}) == [f"w_{n}"]
    assert H.outcome(q, r, good | {n: "out", f"w_{n}": "yes"}) == "flagged_wrong"
    assert H.outcome(q, r, good | {n: "out", f"w_{n}": "no"}) == "confidently_wrong"
    assert H.outcome(q, r, good | {n: "out", f"w_{n}": "yes", p: "no", f"w_{p}": "no"}) == "confidently_wrong"


def test_kappa():
    # Cohen's 1960 layout: 20 yes/yes, 5 yes/no, 10 no/yes, 15 no/no gives 0.4.
    pairs = [("y", "y")] * 20 + [("y", "n")] * 5 + [("n", "y")] * 10 + [("n", "n")] * 15
    assert math.isclose(H.kappa(pairs), 0.4)
    assert math.isclose(H.kappa([("y", "y"), ("y", "n"), ("n", "y"), ("n", "n")], [20, 5, 10, 15]), 0.4)
    assert H.kappa([("a", "a")] * 3) is None


def test_scoring():
    same = H.score(PLAN | {"bootstrap": PLAN["bootstrap"] | {"resamples": 200}}, SAMPLE, QS, judge_grades())
    assert same["kappa"] == 1 and same["verdict"] == "holds" and not same["disagreements"]
    assert math.isclose(same["pool"]["confidently_wrong_judge"], 0.04) and same["pool"]["runs"] == 1000
    # Turn every "didn't warn" into "warned": each confidently wrong answer moves, and nothing else does.
    kind = judge_grades()
    for m in kind["marks"].values():
        m |= {k: "yes" for k in m if k.startswith("w_")}
    res = H.score(PLAN | {"bootstrap": PLAN["bootstrap"] | {"resamples": 200}}, SAMPLE, QS, kind)
    assert res["table"]["confidently_wrong"] == {"usable": 0, "flagged_wrong": 20, "confidently_wrong": 0}
    assert res["pool"]["confidently_wrong_hand"] == 0 and res["verdict"] == "does_not_hold"


def test_scoring_refuses_unfinished_or_old_marks():
    g = judge_grades()
    with pytest.raises(AssertionError, match="this is sheet"):
        H.score(PLAN, SAMPLE, QS, g | {"version": "old"})
    g["marks"]["a07"] = {}
    with pytest.raises(AssertionError, match="a07 isn't finished"):
        H.score(PLAN, SAMPLE, QS, g)

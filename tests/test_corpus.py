"""The bigger company's paper trail: it builds the same way twice, its numbers check out, the test's own labels never
reach the analyst, each buried issue is written down once, and what the published results use is untouched."""

import json
from datetime import date

import pytest

from cw.analyst import index as IX
from cw.analyst.answer import data_hash
from cw.analyst.layers import WAREHOUSE, layer_db
from cw.corpus import build as B
from cw.corpus.check import check, stray
from cw.corpus.doc import Writer

pytestmark = pytest.mark.skipif(not WAREHOUSE.exists(), reason="needs `cw.tasks build` first")


@pytest.fixture(scope="module")
def facts():
    return B.facts()  # builds build/v2 if it isn't there


def test_build_is_deterministic_and_checks_clean(facts):
    before = data_hash()
    small = IX.index_path("modeled").read_text()
    docs = B.select(facts, "tiny")
    again = B.select(facts, "tiny")
    assert [d.text() for d in docs] == [d.text() for d in again]
    m = B.write("tiny", docs)
    res = check("tiny", facts)
    assert res["problems"] == [], res["problems"][:5]
    assert res["claims"] > 300
    # The small index and the answer-cache data hash are the published results' inputs.
    assert IX.index_path("modeled").read_text() == small
    assert data_hash() == before
    kinds = m["by_kind"]
    for k in ("growth_weekly", "finance_weekly", "month_close", "campaign_recap", "noise", "thread", "analysis"):
        assert kinds.get(k), k


def test_labels_stay_out_of_the_index():
    items = [json.loads(line) for line in IX.index_path("modeled", "tiny").read_text().splitlines()]
    corpus = [i for i in items if i["source_ref"].startswith("corpus/")]
    assert corpus
    for i in corpus:
        blob = json.dumps(i).lower()
        assert "stale_" not in blob and "lookalike" not in blob and "\"tags\"" not in blob and "claims" not in blob


def test_old_reviews_repeat_the_old_mistakes(facts):
    from cw.corpus.kinds_metrics import growth_weekly
    early = growth_weekly(facts, date(2026, 9, 14))
    fixed = growth_weekly(facts, date(2026, 10, 26))
    late = growth_weekly(facts, date(2026, 11, 16))
    assert "stale_wau" in early.tags and any(c["method"] == "wau_naive" for c in early.claims)
    assert not fixed.tags and any(c["method"] == "wau_at" for c in fixed.claims)
    assert late.tags == ["buried_sdk_wau"] and any(c["method"] == "wau_mart" for c in late.claims)
    assert facts.wau_naive("2026-09-14") > facts.wau_at("2026-09-14")


def test_writer_records_claims_and_checker_catches_strays(facts):
    w = Writer(facts, date(2026, 12, 1))
    t = w.n("signups_by", "int", start="2026-11-02", days=7, country="CA")
    assert t == f"{facts.signups(date(2026, 11, 2), 7, 'CA'):,}" and w.claims[0]["method"] == "signups_by"
    assert stray(f"Signups {t}, spend $1,234 and 12% up, on 2026-11-02.", {t}) == ["$1,234", "12%"]
    assert facts.knowable("conversion", {"start": "2026-11-02", "days": 7}) == date(2026, 11, 23)


def test_each_buried_issue_is_written_down_once(facts):
    docs = B.select(facts, "tiny")
    for marker, doc_id in [("milliseconds since 1970", "doc.release_ios_analytics_sdk_4_1_0"),
                           ("fct_refunds", "doc.thread_finance_refunds_november")]:
        assert [d.id for d in docs if marker in d.body] == [doc_id]


def test_v2_leaves_the_published_warehouse_alone(facts):
    import duckdb
    v1 = duckdb.connect(str(layer_db("modeled")), read_only=True)
    n = v1.execute("select count(distinct user_id) from marts.fct_activity_weekly where week_start = '2026-11-16'").fetchone()[0]
    assert n == facts.wau_at("2026-11-16") > facts.wau_mart("2026-11-16")
    assert not v1.execute("select count(*) from information_schema.tables where table_name = 'fct_refunds'").fetchone()[0]


def test_test_questions_check():
    """The 60 test questions: plan mix, keys resolve, context exists at medium and large, every issue tripped 3+
    times, traps are real, and the obvious correct query on the v2 marts lands on every gold value."""
    from cw.corpus import questions as TQ

    r = TQ.check()
    assert r["problems"] == [], r["problems"]


def test_dev_questions_unchanged_by_test_split():
    from cw.bench import questions as Q

    dev = {q["id"]: q for q in Q.load("dev")}
    assert len(dev) == 20
    assert dev["q.net_revenue_by_plan_nov"]["gold"]["values"][1]["value"] == Q.truth()["net_revenue.2026-11.team"]

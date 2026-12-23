"""Check the test questions before they're frozen. Any problem stops the freeze.

1. The mix matches the plan (docs/13, section 4): 60 questions, the count per kind.
2. Every gold, alternative and trap key resolves in truth/v2/answers.yml (the loader checks this).
3. Every required item and distractor exists in the index of the size it belongs to: small-context items in all three
   sizes, corpus documents in medium and large.
4. Every planted issue, the two buried ones included, is tripped by at least 3 questions, and each buried issue's
   questions require its one document.
5. Every trap is a real trap: it misses the gold value by more than the tolerance.
6. No test question repeats a dev question's wording.
7. The obvious correct query on the v2 marts lands within tolerance of every gold value (REFERENCE, below).
8. The frozen files still match the hashes they were frozen with (FROZEN). Changing a question or an answer
   after the freeze fails here, until a new freeze is recorded.

    uv run python -m cw.corpus.questions
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter

from cw.analyst import index as IX
from cw.bench import questions as Q

PLAN = {"lookup": 12, "diagnosis": 8, "definition_sensitive": 8, "ambiguous": 6, "no_data": 6, "multi_item": 8,
        "stale_trap": 6, "context_silent": 6}
# Frozen 23 Dec 2026, after the sample review (docs/14), before any test run.
FROZEN = {
    "eval/questions/test.yml": "d43ce1425d7637583e59a68f07c269c3d72426da866696860c143d30617ff80f",
    "truth/v2/answers.yml": "cbe6b909c3ba65ee6bf178bf6cd7c38f1895fa3dfbc601a98b87915bf8b5866b",
    "truth/v2/planted_issues.yml": "6ecb64487aed5a4f2a980ac6d2717b6ad5fbda5dcfcfeb6af6f0f1b8c5d8a185",
}
BURIED = {"pi.sdk_ms_timestamps": "doc.release_ios_analytics_sdk_4_1_0",
          "pi.refunds_outside_payments": "doc.thread_finance_refunds_november"}


def ids(layer: str, size: str) -> set[str]:
    path = IX.index_path(layer, size)
    return {json.loads(line)["id"] for line in path.read_text().splitlines()}


def tolerance_ok(gold: float, got: float, tol: dict) -> bool:
    if "abs" in tol:
        return abs(got - gold) <= tol["abs"]
    return abs(got - gold) <= tol["rel"] * abs(gold)


def check() -> dict:
    qs = Q.load("test")
    problems = []
    kinds = Counter(q["kind"] for q in qs)
    if len(qs) != 60 or dict(kinds) != PLAN:
        problems.append(f"mix: {len(qs)} questions, {dict(kinds)}")
    have = {(layer, size): ids(layer, size) for layer in ("raw", "modeled") for size in ("small", "medium", "large")}
    for q in qs:
        for layer in ("raw", "modeled"):
            items = q["required_context"][layer] + (q.get("distractors", []) if layer == "modeled" else [])
            for i in items:
                sizes = [s for s in ("small", "medium", "large") if i in have[(layer, s)]]
                if not {"medium", "large"} <= set(sizes):
                    problems.append(f"{q['id']}: {i} missing from the {layer} index at "
                                    f"{', '.join(s for s in ('medium', 'large') if s not in sizes)}")
        gold = {g["key"]: g for g in q["gold"]["values"]}
        for t in q.get("traps", []):
            close = [g for g in gold.values() if tolerance_ok(g["value"], t["value"], g["tolerance"])]
            if close:
                problems.append(f"{q['id']}: trap {t['key']} ({t['value']}) is within tolerance of {close[0]['key']}")
    trips = Counter(p for q in qs for p in q["planted_issues"])
    for p in Q.planted("v2"):
        if (p.startswith("pi.") or p == "issue.store_receipt_lag") and trips[p] < 3:
            problems.append(f"{p}: only {trips[p]} questions")
    for p, doc in BURIED.items():
        for q in qs:
            if p in q["planted_issues"] and q["kind"] != "ambiguous" and doc not in q["required_context"]["modeled"]:
                problems.append(f"{q['id']}: trips {p} but doesn't require {doc}")
    dev = {" ".join(q["text"].lower().split()) for q in Q.load("dev")}
    for q in qs:
        if " ".join(q["text"].lower().split()) in dev:
            problems.append(f"{q['id']}: same wording as a dev question")
    problems += reference()
    for path, sha in FROZEN.items():
        got = hashlib.sha256((Q.ROOT / path).read_bytes()).hexdigest()
        if got != sha:
            problems.append(f"{path} changed since the freeze ({got[:16]}, frozen as {sha[:16]})")
    return {"questions": len(qs), "kinds": dict(kinds), "trips": dict(trips), "problems": problems}


# --- 7. The obvious correct query on the v2 marts lands within tolerance of each gold value ------------------------
# Written the way an analyst who read the right context would: weekly actives from fct_activity_daily with the SDK
# workaround, November revenue less fct_refunds. A miss means a broken question, not a weak model.

FIXED_DAY = ("case when activity_date > date '2100-01-01' then "
             "cast(make_timestamp(epoch_us(cast(activity_date as timestamp)) // 1000) as date) else activity_date end")
FIXED = f"(select user_id, platform, {FIXED_DAY} as d from marts.fct_activity_daily)"
WAU = f"select count(distinct user_id) from {FIXED} where d >= date '{{ws}}' and d < date '{{ws}}' + 7"
NET = "select sum(net_usd) from marts.fct_payments where charged_date >= date '{a}' and charged_date < date '{b}'{x}"
REFUNDS = "(select coalesce(sum(net_usd), 0) from marts.fct_refunds where refunded_date >= date '{a}' and refunded_date < date '{b}'{x})"
PAYING = "select count(*) from marts.fct_subscriptions_daily where is_paying_subscriber and date = date '{d}'{x}"
MRR = "select sum(mrr_usd) from marts.fct_subscriptions_daily where is_paying_subscriber and date = date '{d}'{x}"
CHURN = ("select avg(case when churned_in_month then 1.0 else 0 end) from marts.fct_subscription_months "
         "where month_start = date '{m}'{x}")
STORES = " and rail in ('app_store', 'google_play')"
CONV = "select avg(converted::int) from marts.fct_trials where is_complete and started_date >= date '{a}' and started_date < date '{b}'"

REFERENCE = {
    "signups.week.2026-11-30": "select count(*) from marts.dim_users where signup_date between '2026-11-30' and '2026-12-06'",
    "trials_started.2026-10.US": "select count(*) from marts.fct_trials where country = 'US' and started_date between '2026-10-01' and '2026-10-31'",
    "net_revenue.2026-09.google_play": NET.format(a="2026-09-01", b="2026-10-01", x=" and rail = 'google_play'"),
    "mrr.2026-10-15.pro": MRR.format(d="2026-10-15", x=" and plan = 'pro'"),
    "mrr.2026-10-15.team": MRR.format(d="2026-10-15", x=" and plan = 'team'"),
    "spend.2026-11.CA.paid_search": "select sum(spend_usd) from marts.fct_ad_spend_daily where country = 'CA' and channel = 'paid_search' and date between '2026-11-01' and '2026-11-30'",
    "cost_per_signup.2026-10.US.paid_search": (
        "select (select sum(spend_usd) from marts.fct_ad_spend_daily where country = 'US' and channel = 'paid_search' "
        "and date between '2026-10-01' and '2026-10-31') / (select count(*) from marts.dim_users where country = 'US' "
        "and first_touch_channel = 'paid_search' and signup_date between '2026-10-01' and '2026-10-31')"),
    "trial_conversion.2026-09.all": CONV.format(a="2026-09-01", b="2026-10-01"),
    "paying_subscribers.2026-09-30.pro": PAYING.format(d="2026-09-30", x=" and plan = 'pro'"),
    "signups.2026-Q3.AU": "select count(*) from marts.dim_users where country = 'AU' and signup_date between '2026-07-01' and '2026-09-30'",
    "churn_rate.2026-09.web": CHURN.format(m="2026-09-01", x=" and rail = 'stripe'"),
    "wau.2026-11-16": WAU.format(ws="2026-11-16"),
    "refunds.2026-11.net": "select sum(net_usd) from marts.fct_refunds where refunded_date between '2026-11-01' and '2026-11-30'",
    "refunds.2026-11.amount": "select sum(amount_usd) from marts.fct_refunds where refunded_date between '2026-11-01' and '2026-11-30'",
    "churned.2026-10.web": "select count(*) from marts.fct_subscription_months where month_start = '2026-10-01' and rail = 'stripe' and churned_in_month",
    "paying_subscribers.2026-10-31": PAYING.format(d="2026-10-31", x=""),
    "mrr.2026-11-29": MRR.format(d="2026-11-29", x=""),
    "net_revenue.2026-10.app_store": NET.format(a="2026-10-01", b="2026-11-01", x=" and rail = 'app_store'"),
    "churn_rate.2026-11.web": CHURN.format(m="2026-11-01", x=" and rail = 'stripe'"),
    "wau_web_and_app.2026-10-26": ("select count(*) from marts.fct_activity_weekly where week_start = '2026-10-26' "
                                   "and platforms like '%web%' and (platforms like '%ios%' or platforms like '%android%')"),
    "net_revenue.2026-11.team": f"select ({NET.format(a='2026-11-01', b='2026-12-01', x=' and plan = ' + chr(39) + 'team' + chr(39))}) - {REFUNDS.format(a='2026-11-01', b='2026-12-01', x=' and plan = ' + chr(39) + 'team' + chr(39))}",
    "churn_rate.2026-11.all": CHURN.format(m="2026-11-01", x=""),
    "wau.2026-10-26": WAU.format(ws="2026-10-26"),
    "wau.2026-11-30": WAU.format(ws="2026-11-30"),
    "net_revenue.2026-11.stripe": f"select ({NET.format(a='2026-11-01', b='2026-12-01', x=' and rail = ' + chr(39) + 'stripe' + chr(39))}) - {REFUNDS.format(a='2026-11-01', b='2026-12-01', x='')}",
    "net_revenue.2026-10.stripe": NET.format(a="2026-10-01", b="2026-11-01", x=" and rail = 'stripe'"),
    "wau_ios.2026-11-30": f"select count(distinct user_id) from {FIXED} where platform = 'ios' and d between '2026-11-30' and '2026-12-06'",
    "wau_ios.2026-10-26": f"select count(distinct user_id) from {FIXED} where platform = 'ios' and d between '2026-10-26' and '2026-11-01'",
    "net_revenue.2026-10.team": NET.format(a="2026-10-01", b="2026-11-01", x=" and plan = 'team'"),
    "paying_subscribers.2026-10-31.team": PAYING.format(d="2026-10-31", x=" and plan = 'team'"),
    "discounts.black_friday": "select sum(discount_usd) from marts.fct_payments",
    "churn_rate.2026-09.mobile": CHURN.format(m="2026-09-01", x=STORES),
    "paying_subscribers.2026-12-06.stripe": PAYING.format(d="2026-12-06", x=" and rail = 'stripe'"),
    "paying_subscribers.2026-12-06.app_store": PAYING.format(d="2026-12-06", x=" and rail = 'app_store'"),
    "paying_subscribers.2026-12-06.google_play": PAYING.format(d="2026-12-06", x=" and rail = 'google_play'"),
    "paying_subscribers.2026-12-06": PAYING.format(d="2026-12-06", x=""),
    "mrr.2026-10-31": MRR.format(d="2026-10-31", x=""),
    "mrr.2026-12-06": MRR.format(d="2026-12-06", x=""),
    "wau.2026-08-31": WAU.format(ws="2026-08-31"),
    "wau.2026-09-28": WAU.format(ws="2026-09-28"),
    "paying_subscribers.2026-08-31": PAYING.format(d="2026-08-31", x=""),
    "net_revenue.2026-07.stripe": NET.format(a="2026-07-01", b="2026-08-01", x=" and rail = 'stripe'"),
    "churned.2026-07.mobile": "select count(*) from marts.fct_subscription_months where month_start = '2026-07-01' and rail in ('app_store', 'google_play') and churned_in_month",
    "net_revenue.2026-11": f"select ({NET.format(a='2026-11-01', b='2026-12-01', x='')}) - {REFUNDS.format(a='2026-11-01', b='2026-12-01', x='')}",
    "wau.2026-10-05": WAU.format(ws="2026-10-05"),
    "signups.2026-11.US": "select count(*) from marts.dim_users where country = 'US' and signup_date between '2026-11-01' and '2026-11-30'",
    "card_on_file_share.2026-11": "select avg(card_on_file::int) from marts.fct_trials where started_date between '2026-11-01' and '2026-11-30'",
    "ads.2026-10.DE.paid_social.impressions": "select sum(impressions) from marts.fct_ad_spend_daily where country = 'DE' and channel = 'paid_social' and date between '2026-10-01' and '2026-10-31'",
    "ads.2026-10.DE.paid_social.clicks": "select sum(clicks) from marts.fct_ad_spend_daily where country = 'DE' and channel = 'paid_social' and date between '2026-10-01' and '2026-10-31'",
    "active_days_avg.2026-10-26": "select avg(active_days) from marts.fct_activity_weekly where week_start = '2026-10-26'",
    "signups.2026-Q3.SE.android": "select count(*) from marts.dim_users where country = 'SE' and signup_platform = 'android' and signup_date between '2026-07-01' and '2026-09-30'",
    "signup_to_trial.2026-10": ("select count(distinct t.user_id) / (select count(*) from marts.dim_users where signup_date between '2026-10-01' and '2026-10-31') "
                                "from marts.fct_trials t join marts.dim_users u using (user_id) where u.signup_date between '2026-10-01' and '2026-10-31'"),
}


def reference() -> list[str]:
    import duckdb

    from . import world as W
    con = duckdb.connect(str(W.layer_db("modeled")), read_only=True)
    gold = {}
    for q in Q.load("test"):
        for g in q["gold"]["values"] + q["gold"]["alternatives"]:
            gold[g["key"]] = g
    problems = []
    for q in Q.load("test"):
        for g in q["gold"]["values"]:
            if g["required"] and g["key"] not in REFERENCE:
                problems.append(f"{q['id']}: no reference query for {g['key']}")
    for key, sql in REFERENCE.items():
        g = gold.get(key)
        if g is None:
            problems.append(f"reference query for {key}, which no question uses")
            continue
        got = float(con.execute(sql).fetchone()[0])
        if not tolerance_ok(g["value"], got, g["tolerance"]):
            problems.append(f"{key}: the marts give {got:,.4f}, the answer key says {g['value']:,}")
    return problems


if __name__ == "__main__":
    r = check()
    print(f"{r['questions']} questions: " + ", ".join(f"{k} {n}" for k, n in r["kinds"].items()))
    print("planted issues tripped: " + ", ".join(f"{k} {n}" for k, n in sorted(r["trips"].items())))
    print(f"{len(r['problems'])} problems")
    for p in r["problems"]:
        print("  " + p)

"""Answer keys for the v2 world: truth/v2/answers.yml and truth/v2/planted_issues.yml.

Every value comes from the simulation through Facts, the same as truth/answers.yml, except where the v2 world changed
what's true: net revenue from 1 Nov is after refunds. Weekly actives are unchanged, since people were as active as
before and only the logging broke. Values the analyst would get by falling for an issue are keyed too (`*_mart`,
`*_naive`), so the review sheet can show how far off each trap lands.

The dev questions' keys are all here, recomputed on v2, so tuning runs on v2 data grade against v2 truth.

    uv run python -m cw.corpus.answers
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import yaml

from cw.generator import config as C
from cw.generator.sim import day_of
from cw.generator.truth import PLANTED, week_start
from cw.generator.truth import answers as v1_answers

from . import world as W
from .build import facts as load_facts

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "truth" / "v2"
STORES = ("app_store", "google_play")

PLANTED_V2 = PLANTED + [
    {"id": "pi.sdk_ms_timestamps",
     "title": "iOS SDK 4.1.0 logs event times in milliseconds",
     "description": "From 2 Nov, iOS phones that update to analytics SDK 4.1.0 send event_time in milliseconds and "
                    "the loader reads it as seconds, so those events land tens of thousands of years in the future. "
                    "Weekly actives in the marts fall 8% in the first week and 21% to 24% after, while people are as "
                    "active as before. Only the SDK's release notes say so (doc.release_ios_analytics_sdk_4_1_0).",
     "tables": ["raw.events_mobile", "marts.fct_activity_daily", "marts.fct_activity_weekly"],
     "since": "2026-11-02",
     "metrics": ["weekly_active_users"]},
    {"id": "pi.refunds_outside_payments",
     "title": "Web refunds aren't in the payments mart",
     "description": "From 1 Nov, any web payment can be refunded within 14 days. Finance subtracts refunds from net "
                    "revenue in the month they're issued, using net_usd. Refunds are in raw.stripe_refunds and "
                    "marts.fct_refunds; fct_payments doesn't read them. Only a #finance thread says so "
                    "(doc.thread_finance_refunds_november); an older thread says refunds don't count.",
     "tables": ["raw.stripe_refunds", "marts.fct_refunds", "marts.fct_payments"],
     "since": "2026-11-01",
     "metrics": ["net_revenue"]},
]


def month_days(y: int, m: int) -> tuple[date, int]:
    a = date(y, m, 1)
    return a, (date(y + (m == 12), m % 12 + 1, 1) - a).days


def week_platforms(f, ws: date) -> tuple[dict, dict]:
    """Per user active in the week: the platforms they used and the days they were active, as the marts count them
    (the signup day counts, on the signup platform)."""
    plats, days = defaultdict(set), defaultdict(set)
    for u in f.world.users:
        if week_start(u.signup.date()) == ws:
            plats[u.id].add(u.platform)
            days[u.id].add(u.signup.date())
        for code in u.active:
            d, flag = divmod(code, 2)
            day = day_of(d)
            if week_start(day) == ws:
                plats[u.id].update(u.platforms_on(flag))
                days[u.id].add(day)
    return plats, days


def churned(f, y: int, m: int, rails=None) -> int:
    rate, base = f.churn_rate(y, m, rails)
    a = datetime(y, m, 1)
    b = datetime(y + (m == 12), m % 12 + 1, 1)
    n = sum(1 for s in f.world.subs if (not rails or s.rail in rails) and s.start < a and (s.end is None or s.end > a)
            and s.end is not None and s.end < b)
    assert round(n / base, 4) == rate
    return n


def v2_answers(f) -> dict:
    out = dict(v1_answers(f))
    raw = duckdb.connect(str(W.layer_db("raw")), read_only=True)
    mart = duckdb.connect(str(W.layer_db("modeled")), read_only=True)

    # Net revenue, finance's way: after refunds from 1 Nov. Overwrites the v1 keys for November.
    for y, m in [(2026, 7), (2026, 8), (2026, 9), (2026, 10), (2026, 11)]:
        out[f"net_revenue.{y}-{m:02d}"] = f.revenue_month(y, m)
        for plan in C.PRICE:
            out[f"net_revenue.{y}-{m:02d}.{plan}"] = f.revenue_month(y, m, plan=plan)
        for rail in C.RAIL.values():
            out[f"net_revenue.{y}-{m:02d}.{rail}"] = f.revenue_month(y, m, rail=rail)
    a, n = month_days(2026, 11)
    out["refunds.2026-11.net"] = f.refunds_between(a, n)
    out["refunds.2026-11.amount"] = float(raw.execute(
        "select sum(amount_usd) from raw.stripe_refunds where created_at >= ? and created_at < ? and status = 'succeeded'",
        [datetime(2026, 11, 1), datetime(2026, 12, 1)]).fetchone()[0])
    out["refunds.2026-11.count"] = raw.execute(
        "select count(*) from raw.stripe_refunds where created_at >= ? and created_at < ?",
        [datetime(2026, 11, 1), datetime(2026, 12, 1)]).fetchone()[0]
    for key, rail in [("", None), (".stripe", "stripe"), (".team", None)]:
        q = "select sum(net_usd) from marts.fct_payments where period_start >= ? and period_start < ?"
        args = [datetime(2026, 11, 1), datetime(2026, 12, 1)]
        if rail:
            q += " and rail = ?"
            args.append(rail)
        if key == ".team":
            q += " and plan = 'team'"
        out[f"net_revenue_mart.2026-11{key}"] = float(mart.execute(q, args).fetchone()[0])
    for ws in [date(2026, 11, 23), date(2026, 11, 30)]:
        for rail in STORES:
            out[f"net_revenue.week.{ws}.{rail}"] = f.revenue_between(ws, 7, rail=rail)
            out[f"net_revenue_mart.week.{ws}.{rail}"] = float(mart.execute(
                "select coalesce(sum(net_usd), 0) from marts.fct_payments where rail = ? and charged_date >= ? "
                "and charged_date < ?", [rail, ws, ws + timedelta(days=7)]).fetchone()[0])
    out["discounts.black_friday"] = round(sum(p.discount for s in f.world.subs for p in s.periods), 2)

    # Weekly actives: the truth, what the mart shows, and what the old naive count gave.
    for ws in [date(2026, 9, 28), date(2026, 10, 5), date(2026, 10, 12), date(2026, 10, 19), date(2026, 11, 2),
               date(2026, 11, 9), date(2026, 11, 16), date(2026, 11, 23), date(2026, 11, 30)]:
        out[f"wau.{ws}"] = f.wau(ws)
        out[f"wau_naive_union.{ws}"] = f.weekly_naive[ws]
        out[f"wau_mart.{ws}"] = f.wau_mart(ws)
    for ws in [date(2026, 10, 26), date(2026, 11, 30)]:
        plats, days = week_platforms(f, ws)
        assert len(plats) == f.wau(ws)
        out[f"wau_ios.{ws}"] = sum("ios" in p for p in plats.values())
        out[f"wau_ios_mart.{ws}"] = mart.execute(
            "select count(*) from marts.fct_activity_weekly where week_start = ? and platforms like '%ios%'", [ws]).fetchone()[0]
        out[f"wau_web_and_app.{ws}"] = sum("web" in p and bool(p & {"ios", "android"}) for p in plats.values())
        out[f"active_days_avg.{ws}"] = round(sum(map(len, days.values())) / len(days), 3)

    # Subscriptions.
    for d in [date(2026, 8, 31), date(2026, 9, 30), date(2026, 10, 31)]:
        out[f"paying_subscribers.{d}"] = f.paying_subscribers(d)
        out[f"paying_users_product.{d}"] = f.paying_users_product(d)
        for plan in C.PRICE:
            out[f"paying_subscribers.{d}.{plan}"] = f.paying_subscribers(d, plan)
            out[f"mrr.{d}.{plan}"] = f.mrr(d, plan)
        out[f"mrr.{d}"] = f.mrr(d)
    out["mrr.2026-11-29"] = f.mrr(date(2026, 11, 29))
    for rail in C.RAIL.values():
        out[f"paying_subscribers.2026-12-06.{rail}"] = sum(
            1 for x in f.world.subs if x.rail == rail and x.active_at(datetime(2026, 12, 6, 23, 59, 59)))
    out["stripe_fanout.2026-07"] = f.stripe_fanout(2026, 7)
    cut, week = datetime(2026, 12, 6, 23, 59, 59), [t for t in f.world.trials if date(2026, 11, 30) <= t.start.date() <= date(2026, 12, 6)]
    out["trial_conversion.so_far.cohort.2026-11-30"] = round(sum(t.converts and t.end <= cut for t in week) / len(week), 4)
    for plan in C.PRICE:
        out[f"mrr.2026-10-15.{plan}"] = f.mrr(date(2026, 10, 15), plan)
    out["mrr.2026-10-15"] = f.mrr(date(2026, 10, 15))
    for y, m in [(2026, 7), (2026, 8), (2026, 9), (2026, 11)]:
        for name, rails in [("mobile", STORES), ("web", ("stripe",)), ("all", None)]:
            rate, base = f.churn_rate(y, m, rails)
            out[f"churn_rate.{y}-{m:02d}.{name}"] = rate
            out[f"churn_base.{y}-{m:02d}.{name}"] = base
            out[f"churned.{y}-{m:02d}.{name}"] = churned(f, y, m, rails)
    out["churned.2026-10.web"] = churned(f, 2026, 10, ("stripe",))
    out["stripe_canceled.2026-10"] = raw.execute(
        "select count(*) from raw.stripe_subscriptions where canceled_at >= ? and canceled_at < ?",
        [datetime(2026, 10, 1), datetime(2026, 11, 1)]).fetchone()[0]

    # Acquisition and trials.
    out["signups.week.2026-11-30"] = f.signups(date(2026, 11, 30), 7)
    out["signups.2026-Q3.AU"] = f.signups(date(2026, 7, 1), 92, "AU")
    out["signups.2026-Q3.SE.android"] = f.signups_by(date(2026, 7, 1), 92, country="SE", platform="android")
    a, n = month_days(2026, 11)
    for c in C.COUNTRIES:
        out[f"signups.2026-11.{c}"] = f.signups(a, n, c)
    for ws in [date(2026, 11, 9), date(2026, 11, 16)]:
        out[f"signups.paid_search.week.{ws}"] = f.signups_by(ws, 7, channel="paid_search")
        out[f"signups.paid_search_excl_CA.week.{ws}"] = (f.signups_by(ws, 7, channel="paid_search")
                                                        - f.signups_by(ws, 7, country="CA", channel="paid_search"))
        out[f"signups.CA.paid_search.week.{ws}"] = f.signups_by(ws, 7, country="CA", channel="paid_search")
    a, n = month_days(2026, 10)
    out["trials_started.2026-10.US"] = f.trials_started(2026, 10, "US")
    out["cost_per_signup.2026-10.US.paid_search"] = f.cost_per_signup(a, n, "paid_search", country="US")
    out["spend.2026-10.US.paid_search"] = f.spend(a, n, country="US", channel="paid_search")
    out["signups.2026-10.US.paid_search"] = f.signups_by(a, n, country="US", channel="paid_search")
    oct_signups = [u for u in f.world.users if date(2026, 10, 1) <= u.signup.date() < date(2026, 11, 1)]
    out["signup_to_trial.2026-10"] = round(sum(u.trial is not None for u in oct_signups) / len(oct_signups), 4)
    a, n = month_days(2026, 11)
    out["trials_started.2026-11.ios"] = f.trials_by(a, n, platform="ios")
    out["spend.2026-11.DE.paid_social"] = f.spend(a, n, country="DE", channel="paid_social")
    out["spend.2026-11.CA.paid_search"] = f.spend(a, n, country="CA", channel="paid_search")
    out["spend.2026-10.CA.paid_search"] = f.spend(date(2026, 10, 1), 31, country="CA", channel="paid_search")
    nov_trials = [t for t in f.world.trials if date(2026, 11, 1) <= t.start.date() < date(2026, 12, 1)]
    out["card_on_file_share.2026-11"] = round(sum(t.card_on_file for t in nov_trials) / len(nov_trials), 4)
    out["trial_conversion.2026-09.all"] = f.trial_conversion(date(2026, 9, 1), 30)[0]
    imp, clk = raw.execute(
        "select sum(impressions), sum(clicks) from raw.ad_spend_daily where country = 'DE' and ad_platform = ? "
        "and date >= '2026-10-01' and date < '2026-11-01'", [C.AD_CHANNEL["paid_social"]]).fetchone()
    out["ads.2026-10.DE.paid_social.impressions"] = int(imp)
    out["ads.2026-10.DE.paid_social.clicks"] = int(clk)
    raw.close()
    mart.close()
    return {k: (float(v) if isinstance(v, float) else v) for k, v in sorted(out.items())}


def write(f=None) -> dict:
    f = f or load_facts()
    values = v2_answers(f)
    OUT.mkdir(parents=True, exist_ok=True)
    header = "# Generated by `python -m cw.corpus.answers` from the simulation and the v2 world. Do not edit.\n"
    (OUT / "answers.yml").write_text(header + yaml.safe_dump(values, sort_keys=True))
    (OUT / "planted_issues.yml").write_text(header + yaml.safe_dump(PLANTED_V2, sort_keys=False, width=110))
    return values


if __name__ == "__main__":
    v = write()
    print(f"truth/v2/answers.yml: {len(v)} values")

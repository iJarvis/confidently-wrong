"""Reference SQL on the modeled layer, checked against the simulation's truth.

`python -m cw.bench.reference` fails if Part 2's models disagree with truth/answers.yml
beyond tolerance. A failure means a bug in the models (or the generator), not in the AI.
"""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parents[2]

WAU = "select count(*) from marts.fct_activity_weekly where week_start = date '{ws}'"
PAYING = "select count(*) from marts.fct_subscriptions_daily where date = date '{d}'{extra}"
MRR = "select sum(mrr_usd) from marts.fct_subscriptions_daily where date = date '{d}'"
NET = ("select sum(net_usd) from marts.fct_payments where charged_at >= timestamp '2026-11-01' "
       "and charged_at < timestamp '2026-12-01'{extra}")
CONV = ("select avg(case when converted then 1.0 else 0 end) from marts.fct_trials "
        "where is_complete and cohort_week = date '{ws}'{extra}")
CHURN = ("select avg(case when churned_in_month then 1.0 else 0 end) from marts.fct_subscription_months "
         "where month_start = date '2026-10-01'{extra}")

CHECKS: dict[str, tuple[str, float]] = {}  # truth key -> (sql, relative tolerance or absolute for rates)
for ws in ["2026-08-31", "2026-09-21", "2026-10-26", "2026-11-30"]:
    CHECKS[f"wau.{ws}"] = (WAU.format(ws=ws), 0.0)
for d in ["2026-11-30", "2026-12-06"]:
    CHECKS[f"paying_subscribers.{d}"] = (PAYING.format(d=d, extra=""), 0.01)
    CHECKS[f"paying_subscribers.{d}.pro"] = (PAYING.format(d=d, extra=" and plan = 'pro'"), 0.01)
    CHECKS[f"mrr.{d}"] = (MRR.format(d=d), 0.01)
CHECKS["net_revenue.2026-11"] = (NET.format(extra=""), 0.001)
CHECKS["net_revenue.2026-11.team"] = (NET.format(extra=" and plan = 'team'"), 0.001)
CHECKS["trials_started.2026-11.CA"] = (
    "select count(*) from marts.fct_trials where country = 'CA' and started_at >= timestamp '2026-11-01' "
    "and started_at < timestamp '2026-12-01'", 0.0)
for ws in ["2026-11-09", "2026-11-16"]:
    CHECKS[f"trial_conversion.CA.cohort.{ws}"] = (CONV.format(ws=ws, extra=" and country = 'CA'"), 0.005)
    CHECKS[f"trial_conversion.CA.excl_paid_search.cohort.{ws}"] = (
        CONV.format(ws=ws, extra=" and country = 'CA' and first_touch_channel <> 'paid_search'"), 0.005)
CHECKS["trial_conversion.CA.excl_paid_search.6w_before_pause"] = (
    "select avg(case when converted then 1.0 else 0 end) from marts.fct_trials where is_complete and country = 'CA' "
    "and first_touch_channel <> 'paid_search' and cohort_week between date '2026-10-05' and date '2026-11-09'", 0.005)
CHECKS["trial_conversion.2026-10.paid_search"] = (
    "select avg(case when converted then 1.0 else 0 end) from marts.fct_trials where first_touch_channel = 'paid_search' "
    "and started_at >= timestamp '2026-10-01' and started_at < timestamp '2026-11-01'", 0.005)
CHECKS["churn_rate.2026-10.mobile"] = (CHURN.format(extra=" and rail in ('app_store', 'google_play')"), 0.003)
CHECKS["churn_rate.2026-10.web"] = (CHURN.format(extra=" and rail = 'stripe'"), 0.003)
CHECKS["signups.CA.week.2026-11-16"] = (
    "select count(*) from marts.dim_users where country = 'CA' and signup_at >= timestamp '2026-11-16' "
    "and signup_at < timestamp '2026-11-23'", 0.0)

RATES = ("trial_conversion", "churn_rate")


def main() -> int:
    truth = yaml.safe_load((ROOT / "truth" / "answers.yml").read_text())
    con = duckdb.connect(str(ROOT / "build" / "warehouse.duckdb"), read_only=True)
    bad = 0
    for key, (sql, tol) in CHECKS.items():
        got = float(con.execute(sql).fetchone()[0])
        want = float(truth[key])
        diff = abs(got - want) if key.startswith(RATES) else abs(got - want) / max(abs(want), 1e-9)
        ok = diff <= tol + 1e-9
        bad += not ok
        print(f"{'ok ' if ok else 'BAD'} {key:<52} model={got:>12,.4f} truth={want:>12,.4f}")
    print(f"{len(CHECKS) - bad}/{len(CHECKS)} match")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

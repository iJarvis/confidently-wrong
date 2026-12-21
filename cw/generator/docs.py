"""Shiftnook's paper trail: definitions, notes, a campaign calendar and past analyses.

Written as markdown with front matter under company/docs/, plus the business events the
docs describe under context/events/. Numbers in the docs come from the simulation, so a
corrected analysis really was wrong in the way its correction says.
"""

from __future__ import annotations

import shutil
from datetime import date, timedelta
from pathlib import Path

import yaml

from . import config as C
from .truth import Truth


def _fm(meta: dict) -> str:
    return "---\n" + yaml.safe_dump(meta, sort_keys=False, width=110) + "---\n\n"


def _pct(x: float, digits: int = 1) -> str:
    return f"{x * 100:.{digits}f}%"


def _usd(x: float) -> str:
    return f"${x:,.0f}"


def write_docs(world, t: Truth, values: dict, root: Path) -> int:
    docs_dir = root / "company" / "docs"
    if docs_dir.exists():
        shutil.rmtree(docs_dir)
    docs: list[tuple[str, dict, str]] = []

    def add(path: str, meta: dict, body: str) -> None:
        meta.setdefault("access", ["all_staff"])
        docs.append((path, meta, body.strip() + "\n"))

    # --- definitions and decisions -------------------------------------------------------
    add("finance/metrics-handbook.md",
        {"id": "doc.finance_metrics_handbook", "title": "Finance metrics handbook", "date": "2026-09-15",
         "author": "role.finance_lead", "status": "current", "topics": ["revenue", "subscriptions"],
         "entities": ["metric.paying_subscribers", "metric.mrr", "metric.net_revenue", "metric.churn_rate"],
         "defines": [{"family": "paying_subscribers", "owner": "role.finance_lead"},
                     {"family": "revenue", "owner": "role.finance_lead"}]},
        f"""
# Finance metrics handbook

These are the definitions finance reports to the board. If a dashboard disagrees with this page, this page wins.

**Paying subscriber.** A subscription in a paid billing period at the end of the day, on any billing rail (Stripe on
web, the App Store, Google Play). Trials never count, with or without a card on file.

**MRR (monthly recurring revenue).** The sum of the monthly list price of every paying subscription at the end of the
day: ${C.PRICE['pro']:.0f} for Pro and ${C.PRICE['team']:.0f} for Team. Discounts and tax are left out.

**Net revenue.** Money collected from subscription charges in the period, after discounts and before tax (VAT is
excluded), across all three rails, by charge date. App Store and Google Play charges count at the customer price; we
don't net out store fees for this metric.

**Monthly churn rate.** Paid subscriptions active at the start of the month that ended during the month, divided by
paid subscriptions active at the start of the month. A trial that doesn't convert is not churn.

**Mobile subscriptions.** The App Store and Google Play exports have no cancellation date. A mobile subscription has
ended when its last paid period expires and no renewal follows. Renewals reach the warehouse late, up to three days
for the App Store and up to seven for Google Play, so a store period that expired within that window hasn't ended yet.
""")

    add("decisions/2026-09-15-paying-subscribers.md",
        {"id": "doc.decision_paying_subscribers", "title": "Decision: one definition of paying subscriber",
         "date": "2026-09-15", "author": "role.finance_lead", "status": "current",
         "topics": ["subscriptions"], "entities": ["metric.paying_subscribers", "metric.paying_users"]},
        f"""
# Decision: one definition of paying subscriber

**Decided 15 Sep 2026 by the finance lead, with the growth lead and the data lead.**

Until now the growth dashboard reported "paying users", which counted trials with a card on file as paying. Finance
reported paying subscribers, which counts paid subscriptions only. The two numbers drifted apart, and the board saw
both.

From today there is one number: **paying subscribers, as defined in the finance metrics handbook.** The growth
dashboard's "paying users" is retired. Anyone who needs the old number should say so explicitly and call it "paying
users (incl. card-on-file trials)".

On 30 Nov the two definitions gave {values['paying_subscribers.2026-11-30']:,} and
{values['paying_users_product.2026-11-30']:,}.
""")

    add("growth/dashboard-notes.md",
        {"id": "doc.growth_dashboard_notes", "title": "Growth dashboard notes", "date": "2026-06-10",
         "author": "role.growth_analyst", "status": "superseded", "superseded_by": "doc.decision_paying_subscribers",
         "topics": ["subscriptions", "engagement"], "entities": ["metric.paying_users", "metric.weekly_active_users"],
         "defines": [{"family": "paying_subscribers", "owner": "role.growth_lead"}]},
        """
# Growth dashboard notes

How the growth dashboard computes its headline tiles.

- **Paying users:** paid subscriptions plus trials with a card on file, because those trials convert automatically
  unless someone cancels.
- **Weekly actives:** distinct ids across the web tracker (`events_web.user_id`) and the app tracker
  (`events_mobile.device_id`) in the week.
- **Trial conversion:** trials started in a week that reached a paid charge, from `app_trials` and the billing rails.

*Superseded 15 Sep 2026: "paying users" is retired; see the paying subscriber decision.*
""")

    # --- engineering notes ---------------------------------------------------------------
    add("engineering/2026-09-tracker-migration.md",
        {"id": "doc.tracker_migration", "title": "Moving the web app to the app SDK", "date": "2026-09-10",
         "author": "role.data_lead", "status": "current", "topics": ["engagement", "data_platform"],
         "entities": ["metric.weekly_active_users"]},
        f"""
# Moving the web app to the app SDK

From **{C.TRACKER_MIGRATION:%d %b %Y}** every client moves to analytics SDK 4.0. The iOS and Android apps pick it up
as people update the app, over about four weeks. The web app loads it too, and the old web tracker keeps running in
parallel until it is retired (planned for Q1 2027). So for now most web sessions are recorded twice:

- once in `events_web`, keyed by `anonymous_id` and `user_id`
- once in `events_mobile` with `platform = 'web'`, keyed by the SDK's own `device_id`

The SDK doesn't record every web session (about 94% in testing), and it timestamps events when it sends a batch, a few
seconds after the web tracker. The web app never logs the SDK in, so its device ids are not in `identity_map`.

For web activity use `events_web` only, and take `platform = 'web'` rows out of `events_mobile`. Count people through
`identity_map`, never by unioning raw ids from the two tables.
""")

    add("engineering/billing-data.md",
        {"id": "doc.billing_data", "title": "Where billing data comes from", "date": "2026-07-02",
         "author": "role.data_lead", "status": "current", "topics": ["revenue", "subscriptions", "data_platform"],
         "entities": ["metric.net_revenue", "metric.churn_rate", "metric.paying_subscribers"]},
        f"""
# Where billing data comes from

Three billing rails, three exports:

| Rail | Tables | Notes |
|---|---|---|
| Stripe (web) | `stripe_customers`, `stripe_subscriptions`, `stripe_invoices`, `stripe_invoice_lines` | Has `canceled_at` and `ended_at`. A trial that ends unpaid shows up as a canceled subscription |
| App Store (iOS) | `appstore_transactions` | One row per trial or paid period. No cancellation field |
| Google Play (Android) | `googleplay_orders` | One row per trial or paid period. No cancellation field |

Things that catch people out:

- **Invoice lines.** An invoice has a subscription line, sometimes a discount line, and a tax line in the UK and EU.
  The plan is on the line (`price_id`). Don't join invoices to lines and sum invoice amounts: that counts an invoice
  once per line. `amount_paid_usd` also includes VAT.
- **Mobile churn.** The stores don't send a cancellation date. A subscription has ended when its last period expires
  with no renewal after it.
- **Late renewals.** Paid store periods reach the warehouse after the charge: App Store rows within
  {C.STORE_RECEIPT_LAG_DAYS["app_store"]} days, Google Play rows within {C.STORE_RECEIPT_LAG_DAYS["google_play"]} days,
  because they come from Play Console reports. `purchase_date` and `order_time` are the charge time, not the time the row
  arrived, so nothing in the row shows the delay. Until then a renewed subscription looks lapsed.
""")

    # --- marketing and product -----------------------------------------------------------
    add("marketing/campaign-calendar-q4.md",
        {"id": "doc.campaign_calendar_q4", "title": "Campaign calendar, Q4 2026", "date": str(C.CA_PAID_SEARCH_PAUSE + timedelta(days=1)),
         "author": "role.growth_lead", "status": "current", "topics": ["acquisition"],
         "entities": ["metric.trial_conversion"]},
        f"""
# Campaign calendar, Q4 2026

| Dates | Campaign | Where | Notes |
|---|---|---|---|
| All quarter | Search, generic keywords | All 8 countries | Google |
| All quarter | Meta prospecting and retargeting | All 8 countries | |
| {C.BF_PROMO[0]:%d %b} to {C.BF_PROMO[1]:%d %b} | Black Friday: 20% off the first paid month | Web only | Code BLACKFRIDAY20, applied to the first invoice |

**Update {C.CA_PAID_SEARCH_PAUSE + timedelta(days=1):%d %b}:** Canada paid search is **paused from {C.CA_PAID_SEARCH_PAUSE:%d %b}**. The Q4 budget
for Canada ran out early. It restarts in January. Everything else is unchanged.
""")

    add(f"product/{C.ONBOARDING_V2}-onboarding-checklist-v2.md",
        {"id": "doc.launch_onboarding_v2", "title": "Launch: onboarding checklist v2", "date": str(C.ONBOARDING_V2),
         "author": "role.product_lead", "status": "current", "topics": ["product_releases", "trials"],
         "entities": ["metric.trial_conversion"]},
        f"""
# Launch: onboarding checklist v2

Shipped **{C.ONBOARDING_V2:%d %b %Y}** to every new account in Canada, our pilot market, on all platforms. Every other
country gets it on **{C.ONBOARDING_V2_GLOBAL:%d %b %Y}** if the pilot shows no problems.

The new checklist walks a new team through creating a first schedule, inviting a teammate and publishing. We hope it
lifts trial conversion; we'll read out after four weeks.

Checklist interactions aren't tracked yet. The events ship with the January release.
""")

    # --- past analyses -------------------------------------------------------------------
    n0, n1 = values["wau_naive_union.2026-08-31"], values["wau_naive_union.2026-09-21"]
    w0, w1 = values["wau.2026-08-31"], values["wau.2026-09-21"]
    add("analyses/2026-10-05-wau-growth.md",
        {"id": "analysis.wau_growth_sep", "title": "Weekly actives are up sharply since September", "date": "2026-10-05",
         "author": "role.growth_analyst", "status": "corrected", "topics": ["engagement"],
         "entities": ["metric.weekly_active_users"]},
        f"""
# Weekly actives are up sharply since September

Weekly actives went from {n0:,} in the week of 31 Aug to {n1:,} in the week of 21 Sep, up
{_pct(n1 / n0 - 1, 0)}. Most of the jump lands in the week of 14 Sep. Our best guess is the September search campaign.

Method: distinct `user_id` from `events_web` plus distinct `device_id` from `events_mobile`, per week.

> **Correction, 20 Oct 2026 (data lead).** The jump is the tracker migration on 14 Sep, which started recording every
> web event in both tables. Counting people through `identity_map`, weekly actives went from {w0:,} to {w1:,}
> ({_pct(w1 / w0 - 1, 0)}). There was no September search campaign.
""")

    churn_web = values["churn_rate.2026-10.web"]
    add("analyses/2026-08-20-mobile-vs-web-churn.md",
        {"id": "analysis.mobile_vs_web_churn", "title": "Mobile subscribers barely churn", "date": "2026-08-20",
         "author": "role.growth_analyst", "status": "corrected", "topics": ["subscriptions", "retention"],
         "entities": ["metric.churn_rate"]},
        f"""
# Mobile subscribers barely churn

Web subscribers churn at about {_pct(churn_web, 0)} a month. Mobile subscribers show almost no cancellations at all,
so we recommend shifting acquisition spend towards the apps.

Method: subscriptions with a `canceled_at` date in the month, divided by subscriptions active at the start of the month.

> **Correction, 2 Sep 2026 (finance lead).** The App Store and Google Play exports have no cancellation date, so this
> method can't see mobile churn. Measured from expiry dates, mobile churn is close to web churn. The spend
> recommendation is withdrawn.
""")

    sep = {ch: t.trial_conversion(date(2026, 9, 1), 30, channel=ch) for ch in C.CONVERSION}
    rows = "\n".join(f"| {ch.replace('_', ' ')} | {n:,} | {_pct(r)} |" for ch, (r, n) in
                     sorted(sep.items(), key=lambda kv: -kv[1][0]))
    add("analyses/2026-10-02-trial-conversion-by-channel.md",
        {"id": "analysis.trial_conversion_by_channel_sep", "title": "Trial conversion by channel, September cohorts",
         "date": "2026-10-02", "author": "role.growth_analyst", "status": "current",
         "topics": ["acquisition", "trials"], "entities": ["metric.trial_conversion"]},
        f"""
# Trial conversion by channel, September cohorts

Trials started in September, by first-touch channel:

| Channel | Trials | Converted to paid |
|---|---|---|
{rows}

Paid search brings the trials most likely to pay. Any change in the channel mix moves the blended rate, so check the
mix before reading a change in blended conversion as a product effect.
""")

    oct_rev = {p: t.net_revenue(2026, 10, plan=p) for p in C.PRICE}
    add("analyses/2026-11-10-revenue-by-plan-oct.md",
        {"id": "analysis.revenue_by_plan_oct", "title": "Net revenue by plan, October", "date": "2026-11-10",
         "author": "role.finance_analyst", "status": "current", "topics": ["revenue"],
         "entities": ["metric.net_revenue"]},
        f"""
# Net revenue by plan, October

| Plan | Net revenue |
|---|---|
| Pro | {_usd(oct_rev['pro'])} |
| Team | {_usd(oct_rev['team'])} |
| Total | {_usd(sum(oct_rev.values()))} |

Team brings in more revenue than Pro on far fewer subscriptions.

Method: Stripe invoice lines of type `subscription` and `discount` (tax excluded), plus App Store and Google Play paid
transactions, by charge date.
""")

    add("ownership.md",
        {"id": "doc.ownership", "title": "Who owns what", "date": "2026-09-15", "author": "role.data_lead",
         "status": "current", "topics": ["data_platform"], "entities": []},
        """
# Who owns what

| Area | Owner |
|---|---|
| Paying subscribers, MRR, net revenue, churn | Finance lead |
| Trial conversion, acquisition, campaigns | Growth lead |
| Weekly actives, event tracking, data models | Data lead |
| Onboarding and product releases | Product lead |
| Support tickets and customer surveys | Customer success lead |

Support tickets live in the helpdesk tool and survey results live in the survey tool. Neither is in the warehouse yet.
""")

    for path, meta, body in docs:
        f = docs_dir / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(_fm(meta) + body)

    _write_events(root)
    return len(docs)


EVENTS = [
    {"id": "event.tracker_migration", "kind": "data_change", "title": "Every client moves to analytics SDK 4.0, the web app included",
     "period": {"start": str(C.TRACKER_MIGRATION), "end": None}, "scope": {"platforms": ["web", "ios", "android"]},
     "description": "The web app also loads the SDK, so most web sessions are recorded by both trackers until the web "
                    "tracker is retired. The SDK's web device ids are not in identity_map.",
     "source_doc": "doc.tracker_migration", "owner": "role.data_lead", "topics": ["engagement", "data_platform"]},
    {"id": "event.paying_definition_agreed", "kind": "decision", "title": "Finance definition of paying subscriber adopted",
     "period": {"start": "2026-09-15", "end": None}, "scope": {},
     "description": "Growth's 'paying users' (incl. card-on-file trials) retired.",
     "source_doc": "doc.decision_paying_subscribers", "owner": "role.finance_lead", "topics": ["subscriptions"]},
    {"id": "event.onboarding_checklist_v2", "kind": "launch", "title": "Onboarding checklist v2, Canada pilot",
     "period": {"start": str(C.ONBOARDING_V2), "end": None},
     "scope": {"countries": C.ONBOARDING_V2_PILOT, "platforms": ["web", "ios", "android"]},
     "description": "New onboarding checklist for every new account in Canada.",
     "source_doc": "doc.launch_onboarding_v2", "owner": "role.product_lead", "topics": ["product_releases", "trials"]},
    {"id": "event.onboarding_checklist_v2_global", "kind": "launch", "title": "Onboarding checklist v2, all countries",
     "period": {"start": str(C.ONBOARDING_V2_GLOBAL), "end": None},
     "scope": {"countries": "all", "platforms": ["web", "ios", "android"]},
     "description": "The checklist reaches new accounts in every country.",
     "source_doc": "doc.launch_onboarding_v2", "owner": "role.product_lead", "topics": ["product_releases", "trials"]},
    {"id": "event.ca_paid_search_pause", "kind": "campaign_change", "title": "Paid search paused in Canada",
     "period": {"start": str(C.CA_PAID_SEARCH_PAUSE), "end": None}, "scope": {"countries": ["CA"], "channels": ["paid_search"]},
     "description": "Canada's Q4 paid-search budget ran out; spend went to zero.",
     "source_doc": "doc.campaign_calendar_q4", "owner": "role.growth_lead", "topics": ["acquisition"]},
    {"id": "event.black_friday_promo", "kind": "campaign", "title": "Black Friday: 20% off the first paid month",
     "period": {"start": str(C.BF_PROMO[0]), "end": str(C.BF_PROMO[1])}, "scope": {"platforms": ["web"]},
     "description": "Code BLACKFRIDAY20 on the first invoice of new web subscriptions.",
     "source_doc": "doc.campaign_calendar_q4", "owner": "role.growth_lead", "topics": ["acquisition", "revenue"]},
]


def _write_events(root: Path) -> None:
    d = root / "context" / "events"
    d.mkdir(parents=True, exist_ok=True)
    for old in d.glob("*.yml"):
        old.unlink()
    for e in EVENTS:
        e = dict(e, access=["all_staff"])
        (d / f"{e['period']['start']}-{e['id'].split('.', 1)[1]}.yml").write_text(
            "# Generated from company/docs by `make data`.\n" + yaml.safe_dump(e, sort_keys=False, width=110))

"""Documents that carry numbers: weekly reviews, finance closes, campaign recaps and briefs, experiments, and the
analyses and decks that use the wrong method or a look-alike metric.

Each builder returns one Doc. Dates are chosen so every number was knowable on the document's date, and the
document reports what the company believed then: weekly actives counted the naive way until the 20 Oct correction,
and growth's 'paying users' until finance's definition was adopted on 15 Sep.
"""

from __future__ import annotations

import math
import random
from datetime import date, timedelta

from cw.generator import config as C

from .doc import Doc, Writer

WAU_FIXED = date(2026, 10, 20)        # the correction to analysis.wau_growth_sep
PAYING_AGREED = date(2026, 9, 15)     # doc.decision_paying_subscribers
MOBILE_CHURN_FIXED = date(2026, 9, 2)  # the correction to analysis.mobile_vs_web_churn
SDK_WEEK = date(2026, 11, 2)          # iOS SDK 4.1.0 (cw/corpus/world.py): growth's dashboard reads the mart from here on
CHANNELS = ["paid_search", "paid_social", "organic", "referral"]
PAID = ["paid_search", "paid_social"]
COUNTRY_NAMES = {"US": "the US", "CA": "Canada", "GB": "the UK", "DE": "Germany", "FR": "France", "AU": "Australia",
                 "NL": "the Netherlands", "SE": "Sweden"}
PLATFORM_NAMES = {"web": "web", "ios": "iOS", "android": "Android"}
RAIL_NAMES = {"stripe": "Stripe (web)", "app_store": "App Store", "google_play": "Google Play"}


def dm(d: date) -> str:
    return f"{d.day} {d:%b}"


def dmy(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def ch(c: str) -> str:
    return c.replace("_", " ")


def word(v: float | None, up="up", down="down", flat="flat") -> str:
    if v is None or abs(v) < 0.005:
        return flat
    return up if v > 0 else down


def events_in(a: date, b: date, w: Writer) -> list[str]:
    """Business events that fall in [a, b), in the words a weekly review would use."""
    out = []
    if a <= C.TRACKER_MIGRATION < b:
        out.append("Every client moved to analytics SDK 4.0 on 14 Sep, and the web app now loads it too.")
    if a <= C.CA_PAID_SEARCH_PAUSE < b:
        out.append("Canada paid search stopped on 16 Nov, when its Q4 budget ran out.")
    if a <= C.ONBOARDING_V2 < b:
        out.append("Onboarding checklist v2 started its Canada pilot on 16 Nov.")
    if a <= C.ONBOARDING_V2_GLOBAL < b:
        out.append("Onboarding checklist v2 reached every country on 30 Nov.")
    if a <= C.BF_PROMO[0] < b:
        out.append(f"The Black Friday offer, {w.const('bf_discount', C.BF_DISCOUNT, 'pct0')} off the first paid month "
                   "on web, ran from 27 to 30 Nov.")
    return out


# --- growth -----------------------------------------------------------------------------------------------------------

def growth_weekly(f, ws: date) -> Doc:
    d = ws + timedelta(days=7)
    w = Writer(f, d)
    prev = ws - timedelta(days=7)
    first = ws - timedelta(days=7) < C.START
    cohort = ws - timedelta(days=14)
    lines = [f"# Growth weekly review, week of {dm(ws)}", "",
             f"Covers Monday {dm(ws)} to Sunday {dm(ws + timedelta(days=6))}. Written {dm(d)} by the growth analyst.", ""]
    total = w.n("signups_by", "int", start=ws, days=7)
    head = f"**Signups:** {total}"
    if not first:
        head += f", {w.n('change', 'spct0', method='signups_by', a={'start': prev, 'days': 7}, b={'start': ws, 'days': 7})} on the week before"
    lines += [head + f". **Trials started:** {w.n('trials_by', 'int', start=ws, days=7)}.", ""]
    lines += ["| Channel | Signups | Trials started |", "|---|---|---|"]
    for c in CHANNELS:
        lines.append(f"| {ch(c)} | {w.n('signups_by', 'int', start=ws, days=7, channel=c)} | "
                     f"{w.n('trials_by', 'int', start=ws, days=7, channel=c)} |")
    lines += ["", "By platform: " + ", ".join(f"{PLATFORM_NAMES[p]} {w.n('signups_by', 'int', start=ws, days=7, platform=p)}"
                                               for p in C.PLATFORMS) + "."]
    if cohort >= C.START:
        lines += ["", f"**Trial conversion**, trials started in the week of {dm(cohort)} (now complete): "
                  f"{w.n('conversion', 'pct1', start=cohort, days=7)} overall; "
                  + ", ".join(f"{ch(c)} {w.n('conversion', 'pct1', start=cohort, days=7, channel=c)}" for c in CHANNELS) + "."]
    if d < WAU_FIXED:
        wau = w.n("wau_naive", "int", ws=ws)
        note = "web user ids plus mobile device ids, as on the growth dashboard"
        chg = "" if first else f" ({w.n('change', 'spct0', method='wau_naive', a={'ws': prev}, b={'ws': ws})})"
    else:
        # The dashboard reads the weekly actives mart. Before the iOS SDK change that's the true count; from it on, the
        # mart misses most iOS activity and growth never hears why.
        src = "wau_mart" if ws >= SDK_WEEK else "wau_at"
        wau = w.n(src, "int", ws=ws)
        note = "people, counted through identity_map"
        chg = "" if first else f" ({w.n('change', 'spct0', method=src, a={'ws': prev}, b={'ws': ws})})"
    lines += ["", f"**Weekly active users:** {wau}{chg}, {note}."]
    if d < PAYING_AGREED:
        lines += ["", f"**Paying users** (growth dashboard: paid subscriptions plus trials with a card on file), "
                  f"end of {dm(ws - timedelta(days=1))}: {w.n('paying_product_at', 'int', d=ws - timedelta(days=1))}."]
    notes = events_in(ws, ws + timedelta(days=7), w)
    if ws == C.TRACKER_MIGRATION:
        notes.append("Weekly actives jumped this week. Our best guess is the September search campaign; more next week.")
    if d >= WAU_FIXED and d - timedelta(days=7) < WAU_FIXED:
        notes.append("From this review on, weekly actives count people through identity_map, following the data lead's "
                     "correction of 20 Oct. Earlier reviews counted web users and mobile devices separately.")
    if d >= PAYING_AGREED and d - timedelta(days=7) < PAYING_AGREED:
        notes.append("We've dropped 'paying users' from this review. Finance's paying-subscriber definition is the one we "
                     "report now, in the finance weekly.")
    if ws == SDK_WEEK + timedelta(days=7):
        notes.append("Weekly actives fell again, mostly on iOS. Probably seasonal: hospitality customers cut shifts in "
                     "November. We'll look again in December.")
    if notes:
        lines += ["", "**Notes.** " + " ".join(notes)]
    body = "\n".join(lines)
    doc = Doc(id=f"doc.growth_weekly_{ws:%Y_%m_%d}", path=f"growth/weekly/{ws}-growth-weekly.md",
              title=f"Growth weekly review, week of {dm(ws)}", date=d, author="role.growth_analyst", kind="growth_weekly",
              topics=["acquisition", "trials", "engagement"],
              entities=["metric.weekly_active_users", "metric.trial_conversion"],
              tags=(["stale_wau"] if d < WAU_FIXED else []) + (["stale_paying"] if d < PAYING_AGREED else [])
              + (["buried_sdk_wau"] if ws >= SDK_WEEK else []))
    return w.done(doc, body)


def country_weekly(f, ws: date, country: str) -> Doc:
    d = ws + timedelta(days=7)
    w = Writer(f, d)
    cohort = ws - timedelta(days=14)
    name = COUNTRY_NAMES[country]
    lines = [f"# {name[0].upper() + name[1:]}, growth week of {dm(ws)}", "",
             f"**Signups:** {w.n('signups_by', 'int', start=ws, days=7, country=country)}. "
             f"**Trials started:** {w.n('trials_by', 'int', start=ws, days=7, country=country)}.", "",
             "| Channel | Signups | Spend | Cost per signup |", "|---|---|---|---|"]
    for c in CHANNELS:
        n = f.signups_by(ws, 7, country=country, channel=c)
        if c in PAID and f.spend(ws, 7, country=country, channel=c) > 0 and n:
            lines.append(f"| {ch(c)} | {w.n('signups_by', 'int', start=ws, days=7, country=country, channel=c)} | "
                         f"{w.n('spend', 'usd0', start=ws, days=7, country=country, channel=c)} | "
                         f"{w.n('cost_per_signup', 'usd2', start=ws, days=7, country=country, channel=c)} |")
        else:
            lines.append(f"| {ch(c)} | {w.n('signups_by', 'int', start=ws, days=7, country=country, channel=c)} | none | n/a |")
    if cohort >= C.START and f.trials_by(cohort, 7, country=country):
        lines += ["", f"Trials started the week of {dm(cohort)} converted at "
                  f"{w.n('conversion', 'pct1', start=cohort, days=7, country=country)}."]
    notes = [e for e in events_in(ws, ws + timedelta(days=7), w) if "Canada" not in e or country == "CA"]
    if notes:
        lines += ["", "**Notes.** " + " ".join(notes)]
    doc = Doc(id=f"doc.country_weekly_{country.lower()}_{ws:%Y_%m_%d}",
              path=f"growth/countries/{country.lower()}/{ws}-{country.lower()}-weekly.md",
              title=f"{name[0].upper() + name[1:]}, growth week of {dm(ws)}", date=d, author="role.growth_analyst",
              kind="country_weekly", topics=["acquisition", "trials"], entities=["metric.trial_conversion"])
    return w.done(doc, "\n".join(lines))


# --- finance ----------------------------------------------------------------------------------------------------------

def finance_weekly(f, ws: date) -> Doc:
    we = ws + timedelta(days=6)
    d = ws + timedelta(days=15)
    w = Writer(f, d)
    lines = [f"# Finance weekly, week of {dm(ws)}", "",
             f"Closed {dm(d)}, once App Store and Google Play receipts for the week had arrived.", "",
             f"**Paying subscribers**, end of {dm(we)}: {w.n('paying_at', 'int', d=we)} "
             f"(Pro {w.n('paying_at', 'int', d=we, plan='pro')}, Team {w.n('paying_at', 'int', d=we, plan='team')}).",
             f"**MRR**, end of {dm(we)}: {w.n('mrr_at', 'usd0', d=we)}.", "",
             "| Billing rail | Net revenue, week |", "|---|---|"]
    for r in RAIL_NAMES:
        lines.append(f"| {RAIL_NAMES[r]} | {w.n('revenue_between', 'usd0', start=ws, days=7, rail=r)} |")
    lines.append(f"| Total | {w.n('revenue_between', 'usd0', start=ws, days=7)} |")
    if ws - timedelta(days=7) >= C.START and f.paying_at(we - timedelta(days=7)):
        lines += ["", f"Paying subscribers moved {w.n('change', 'spct1', method='paying_at', a={'d': we - timedelta(days=7)}, b={'d': we})} "
                  f"on the week. Net revenue is net of discounts and excludes VAT."]
    notes = events_in(ws, ws + timedelta(days=7), w)
    if notes:
        lines += ["", "**Notes.** " + " ".join(notes)]
    doc = Doc(id=f"doc.finance_weekly_{ws:%Y_%m_%d}", path=f"finance/weekly/{ws}-finance-weekly.md",
              title=f"Finance weekly, week of {dm(ws)}", date=d, author="role.finance_analyst", kind="finance_weekly",
              topics=["revenue", "subscriptions"],
              entities=["metric.paying_subscribers", "metric.mrr", "metric.net_revenue"])
    return w.done(doc, "\n".join(lines))


def month_close(f, year: int, month: int) -> Doc:
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    end = nxt - timedelta(days=1)
    d = nxt + timedelta(days=9)
    w = Writer(f, d)
    name = date(year, month, 1).strftime("%B")
    lines = [f"# Month-end close, {name} {year}", "", f"Prepared by finance on {dm(d)}.", "",
             f"**Net revenue:** {w.n('revenue_month', 'usd0', year=year, month=month)}, after discounts and before tax.", "",
             "| | Net revenue |", "|---|---|"]
    for p in C.PRICE:
        lines.append(f"| {p.title()} | {w.n('revenue_month', 'usd0', year=year, month=month, plan=p)} |")
    for r in RAIL_NAMES:
        lines.append(f"| {RAIL_NAMES[r]} | {w.n('revenue_month', 'usd0', year=year, month=month, rail=r)} |")
    lines += ["", f"**MRR**, {dm(end)}: {w.n('mrr_at', 'usd0', d=end)}. **Paying subscribers:** {w.n('paying_at', 'int', d=end)}."]
    if month > C.START.month:
        lines += [f"**Monthly churn:** {w.n('churn_month', 'pct1', year=year, month=month)} overall, "
                  f"{w.n('churn_month', 'pct1', year=year, month=month, rails=['stripe'])} on web and "
                  f"{w.n('churn_month', 'pct1', year=year, month=month, rails=['app_store', 'google_play'])} on the stores, "
                  "with store subscriptions ended at the expiry of their last paid period."]
    doc = Doc(id=f"doc.month_close_{year}_{month:02d}", path=f"finance/close/{year}-{month:02d}-month-close.md",
              title=f"Month-end close, {name} {year}", date=d, author="role.finance_lead", kind="month_close",
              topics=["revenue", "subscriptions", "retention"],
              entities=["metric.net_revenue", "metric.mrr", "metric.paying_subscribers", "metric.churn_rate"])
    return w.done(doc, "\n".join(lines))


def growth_retention(f, year: int, month: int) -> Doc:
    """Growth's monthly retention note. Before the 2 Sep correction it reads mobile churn from cancellation dates."""
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    d = nxt + timedelta(days=8)
    w = Writer(f, d)
    name = date(year, month, 1).strftime("%B")
    web = w.n("churn_month", "pct1", year=year, month=month, rails=["stripe"])
    if d < MOBILE_CHURN_FIXED:
        mob = (f"Mobile cancellations in {name}: {w.n('mobile_cancellations', 'int', year=year, month=month)}. "
               "App subscribers keep looking stickier than web ones.")
        tags = ["stale_mobile_churn"]
    else:
        mob = (f"Mobile churn, from expiry dates: "
               f"{w.n('churn_month', 'pct1', year=year, month=month, rails=['app_store', 'google_play'])}.")
        tags = []
    body = "\n".join([f"# Retention, {name} {year}", "", f"Web churn: {web} (cancellations in the month over subscribers "
                      "at the start of it). " + mob])
    doc = Doc(id=f"doc.growth_retention_{year}_{month:02d}", path=f"growth/retention/{year}-{month:02d}-retention.md",
              title=f"Retention, {name} {year}", date=d, author="role.growth_analyst", kind="growth_retention",
              topics=["retention", "subscriptions"], entities=["metric.churn_rate"], tags=tags)
    return w.done(doc, body)


def revenue_draft(f, year: int, month: int, superseded: bool) -> Doc:
    """A finance analyst's early Stripe revenue figure, made with the invoice-line join that double counts."""
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    d = nxt + timedelta(days=8)
    w = Writer(f, d)
    name = date(year, month, 1).strftime("%B")
    body = "\n".join([
        f"# Stripe revenue by plan, {name} (draft)", "",
        f"Web revenue in {name} came to {w.n('stripe_fanout', 'usd0', year=year, month=month)}, from paid Stripe invoices "
        "joined to their invoice lines so each charge carries its plan.", "",
        "Method: `stripe_invoices` joined to `stripe_invoice_lines` on invoice_id, summing amount_paid_usd. "
        "Store revenue to follow."])
    doc = Doc(id=f"analysis.stripe_revenue_draft_{year}_{month:02d}",
              path=f"analyses/{d}-stripe-revenue-{name.lower()}-draft.md",
              title=f"Stripe revenue by plan, {name} (draft)", date=d, author="role.finance_analyst", kind="analysis",
              topics=["revenue"], entities=["metric.net_revenue"],
              status="superseded" if superseded else "current",
              superseded_by=f"doc.month_close_{year}_{month:02d}" if superseded else None,
              tags=["fanout", "superseded" if superseded else "stale_unmarked"])
    return w.done(doc, body)


def sales_deck(f, d: date) -> Doc:
    """Sales counts 'paid accounts' as Team subscriptions: a look-alike of paying subscribers."""
    w = Writer(f, d)
    ref = d - timedelta(days=9)
    body = "\n".join([
        f"# Shiftnook for teams: sales one-pager ({d:%B %Y})", "",
        f"- **{w.n('paying_at', 'int', d=ref, plan='team')} paid accounts** run their rotas on Shiftnook Team "
        f"(as of {dm(ref)}).",
        f"- Team is {w.const('team_price', C.PRICE['team'], 'usd0')} a month per workspace, unlimited schedulers.",
        "- Works on web, iOS and Android, with shift swaps, availability and time-off requests.", "",
        "For the sales team only. 'Paid accounts' here means Team workspaces. It isn't the finance count of paying "
        "subscribers."])
    doc = Doc(id=f"doc.sales_onepager_{d:%Y_%m}", path=f"sales/{d}-sales-one-pager.md",
              title=f"Shiftnook for teams: sales one-pager ({d:%B %Y})", date=d, author="role.sales_lead", kind="sales_deck",
              topics=["subscriptions"], entities=["metric.paying_subscribers"], tags=["lookalike_metric"])
    return w.done(doc, body)


def retired_metric_page(f) -> Doc:
    d = date(2026, 6, 10)
    w = Writer(f, d)
    body = "\n".join([
        "# Metric: paying users (growth)", "",
        "Paid subscriptions plus trials with a card on file, at the end of the day. Used on the growth dashboard.", "",
        f"End of {dm(date(2026, 5, 31))}: {w.n('paying_product_at', 'int', d=date(2026, 5, 31))}.", "",
        "Owner: growth analyst."])
    doc = Doc(id="doc.metric_paying_users_growth", path="growth/metrics/paying-users.md", title="Metric: paying users (growth)",
              date=d, author="role.growth_analyst", kind="metric_page", topics=["subscriptions"],
              entities=["metric.paying_users"], status="superseded", superseded_by="doc.decision_paying_subscribers",
              tags=["lookalike_metric", "superseded"])
    return w.done(doc, body)


# --- campaigns --------------------------------------------------------------------------------------------------------

def campaign_recap(f, year: int, month: int, country: str, channel: str) -> Doc | None:
    a = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    days = (min(nxt, C.END + timedelta(days=1)) - a).days
    if a < C.START.replace(day=1) or days < 7:
        return None
    start = max(a, C.START)
    days = (min(nxt, C.END + timedelta(days=1)) - start).days
    d = min(nxt, C.END + timedelta(days=1)) + timedelta(days=3)
    w = Writer(f, d)
    name = COUNTRY_NAMES[country]
    mname = a.strftime("%B")
    if f.spend(start, days, country=country, channel=channel) <= 0:
        return None
    lines = [f"# {ch(channel).capitalize()} recap, {name}, {mname}", "",
             f"Spend {w.n('spend', 'usd0', start=start, days=days, country=country, channel=channel)} for "
             f"{w.n('signups_by', 'int', start=start, days=days, country=country, channel=channel)} signups, so "
             f"{w.n('cost_per_signup', 'usd2', start=start, days=days, country=country, channel=channel)} a signup. "
             f"Trials started from {ch(channel)}: {w.n('trials_by', 'int', start=start, days=days, country=country, channel=channel)}."]
    pa = date(year - (month == 1), (month - 2) % 12 + 1, 1)
    pdays = (a - pa).days
    if pa >= C.START.replace(day=1) and pa >= C.START and f.trials_by(pa, pdays, country=country, channel=channel):
        lines += ["", f"{pa:%B} trials from this channel converted at "
                  f"{w.n('conversion', 'pct1', start=pa, days=pdays, country=country, channel=channel)}."]
    if country == "CA" and channel == "paid_search" and start <= C.CA_PAID_SEARCH_PAUSE < start + timedelta(days=days):
        lines += ["", "Spend stopped on 16 Nov when the Q4 budget ran out, and stays off until January."]
    doc = Doc(id=f"doc.campaign_recap_{country.lower()}_{channel}_{year}_{month:02d}",
              path=f"marketing/recaps/{country.lower()}/{year}-{month:02d}-{channel}.md",
              title=f"{ch(channel).capitalize()} recap, {name}, {mname}", date=d, author="role.growth_lead", kind="campaign_recap",
              topics=["acquisition"], entities=["metric.trial_conversion"])
    return w.done(doc, "\n".join(lines))


def campaign_brief(f, year: int, month: int, country: str, channel: str, rng: random.Random) -> Doc | None:
    a = date(year, month, 1)
    if a < C.START.replace(day=1) or a > C.END:
        return None
    d = a - timedelta(days=rng.randint(3, 9))
    w = Writer(f, d)
    name = COUNTRY_NAMES[country]
    target = round(C.COST_PER_SIGNUP[channel] * rng.uniform(0.9, 1.1))
    angles = ["shift swaps without the group chat", "the rota done in ten minutes", "fewer no-shows",
              "availability in one place", "time-off requests that don't get lost", "the schedule on every phone"]
    body = "\n".join([
        f"# Brief: {ch(channel)} in {name}, {a:%B}", "",
        f"Goal: steady trial volume at a cost per signup near {w.const('target_cps', target, 'usd0')}.",
        f"Message: {rng.choice(angles)}. Audience: shift managers in hospitality, retail and care.",
        f"Creative: {rng.randint(3, 6)} variants, refreshed mid-month. Landing page: the {rng.choice(['pricing', 'swap', 'rota'])} page.",
        "Report: the monthly recap, with conversion once the cohort is complete."])
    doc = Doc(id=f"doc.campaign_brief_{country.lower()}_{channel}_{year}_{month:02d}",
              path=f"marketing/briefs/{country.lower()}/{year}-{month:02d}-{channel}.md",
              title=f"Brief: {ch(channel)} in {name}, {a:%B}", date=d, author="role.growth_lead", kind="campaign_brief",
              topics=["acquisition"])
    return w.done(doc, body)


# --- experiments ------------------------------------------------------------------------------------------------------

EXPERIMENTS = [
    ("pricing-page-annual-toggle", "Annual toggle on the pricing page", "trials"),
    ("signup-google-sso", "Google sign-in on the signup form", "trials"),
    ("trial-reminder-day5", "Day-5 trial reminder email", "converted"),
    ("onboarding-sample-rota", "Sample rota on first login", "trials"),
    ("paywall-copy-team", "Team plan copy on the paywall", "converted"),
    ("swap-nudge", "Shift-swap nudge in the first week", "converted"),
    ("mobile-signup-shortform", "Shorter signup form on mobile", "trials"),
    ("trial-length-banner", "Days-left banner during the trial", "converted"),
    ("invite-flow-v2", "Invite teammates during signup", "trials"),
    ("pricing-social-proof", "Customer logos on the pricing page", "trials"),
]


def experiment(f, i: int, rng: random.Random) -> Doc:
    key, title, what = EXPERIMENTS[i % len(EXPERIMENTS)]
    salt = f"{key}-{i}"
    span = rng.choice([14, 21, 28])
    latest = C.END - timedelta(days=span + C.TRIAL_DAYS + 9)
    start = C.START + timedelta(days=rng.randint(7, (latest - C.START).days))
    country = rng.choice([None, None, "US", "GB", "DE", "CA"])
    platform = rng.choice([None, None, "web", "ios", "android"])
    end = start + timedelta(days=span)
    extra = C.TRIAL_DAYS + 7 if what == "converted" else 0
    d = end + timedelta(days=extra + rng.randint(1, 6))
    w = Writer(f, d)
    scope = " and ".join(x for x in [COUNTRY_NAMES.get(country or ""), PLATFORM_NAMES.get(platform or "")] if x) or "everyone"
    base = "signups" if what == "trials" else "trials"
    label = "started a trial" if what == "trials" else "converted to paid"
    kw = dict(start=start, days=span, salt=salt, country=country, platform=platform)
    ra, rb = f.exp_rate(what, arm="a", **kw), f.exp_rate(what, arm="b", **kw)
    na, nb = f.exp_count(base, arm="a", **kw), f.exp_count(base, arm="b", **kw)
    p = (ra * na + rb * nb) / (na + nb) if na + nb else 0
    se = math.sqrt(p * (1 - p) * (1 / na + 1 / nb)) if na and nb and 0 < p < 1 else None
    z = (rb - ra) / se if se else 0
    verdict = ("The variant looks better and we're shipping it." if z > 1.96 else
               "The variant looks worse, so we're keeping control." if z < -1.96 else
               "No difference we can tell from noise. Keeping control.")
    body = "\n".join([
        f"# Experiment: {title}", "",
        f"Ran {dm(start)} to {dm(end - timedelta(days=1))} for {scope}, split 50/50 by user.", "",
        f"| Arm | {base.title()} | Share that {label} |", "|---|---|---|",
        f"| Control | {w.n('exp_count', 'int', what=base, arm='a', **kw)} | {w.n('exp_rate', 'pct1', what=what, arm='a', **kw)} |",
        f"| Variant | {w.n('exp_count', 'int', what=base, arm='b', **kw)} | {w.n('exp_rate', 'pct1', what=what, arm='b', **kw)} |",
        "", verdict + f" (two-sided test at {w.const('alpha', 0.05, 'pct0')}, z = {z:.2f}.)"])
    doc = Doc(id=f"doc.experiment_{i:03d}_{key.replace('-', '_')}", path=f"product/experiments/{d}-{key}-{i}.md",
              title=f"Experiment: {title}", date=d, author="role.product_lead", kind="experiment",
              topics=["product_releases", "trials"], entities=["metric.trial_conversion"],
              tags=["experiment_false_win"] if z > 1.96 else [])
    return w.done(doc, body)

"""Ground truth computed from the simulation, never from SQL on the warehouse.

Writes truth/answers.yml (a flat map of named values the questions point at) and
truth/planted_issues.yml.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

import yaml

from . import config as C
from .sim import END_TS, World, day_of, web_sdk_records


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def eod(d: date) -> datetime:
    return datetime.combine(d, time(23, 59, 59))


def month_start(year: int, month: int) -> datetime:
    return datetime(year, month, 1)


def next_month(ts: datetime) -> datetime:
    return datetime(ts.year + (ts.month == 12), ts.month % 12 + 1, 1)


class Truth:
    def __init__(self, world: World):
        self.world = world
        self.users = {u.id: u for u in world.users}
        self.weekly: dict[date, set[int]] = defaultdict(set)
        self.weekly_naive: dict[date, int] = defaultdict(int)
        for u in world.users:
            self.weekly[week_start(u.signup.date())].add(u.id)
            ids_by_week: dict[date, set[str]] = defaultdict(set)
            for code in u.active:
                d, flag = divmod(code, 2)
                day = day_of(d)
                ws = week_start(day)
                self.weekly[ws].add(u.id)
                for p in u.platforms_on(flag):
                    if p == "web":
                        ids_by_week[ws].add("web_user")
                        if day >= C.TRACKER_MIGRATION and web_sdk_records(u.id, d):
                            ids_by_week[ws].add("web_sdk_device")
                    else:
                        ids_by_week[ws].add(p)
            for ws, ids in ids_by_week.items():
                self.weekly_naive[ws] += len(ids)

    # --- metrics, following the agreed definitions ---------------------------------
    def wau(self, ws: date) -> int:
        return len(self.weekly[ws])

    def paying_subscribers(self, d: date, plan: str | None = None) -> int:
        ts = eod(d)
        return sum(1 for s in self.world.subs if s.active_at(ts) and (plan is None or s.plan == plan))

    def paying_users_product(self, d: date) -> int:
        """The retired product definition: paid subscriptions plus trials with a card on file."""
        ts = eod(d)
        trials = sum(1 for t in self.world.trials if t.card_on_file and t.start <= ts < t.end)
        return self.paying_subscribers(d) + trials

    def mrr(self, d: date, plan: str | None = None) -> float:
        ts = eod(d)
        return round(sum(C.PRICE[s.plan] for s in self.world.subs if s.active_at(ts) and (plan is None or s.plan == plan)), 2)

    def net_revenue(self, year: int, month: int, plan: str | None = None, rail: str | None = None) -> float:
        a = month_start(year, month)
        b = next_month(a)
        total = 0.0
        for s in self.world.subs:
            if (plan and s.plan != plan) or (rail and s.rail != rail):
                continue
            for p in s.periods:
                if a <= p.start < b:
                    total += p.price - p.discount
        return round(total, 2)

    def trials_started(self, year: int, month: int, country: str | None = None) -> int:
        a = month_start(year, month)
        b = next_month(a)
        return sum(1 for t in self.world.trials
                   if a <= t.start < b and (country is None or self.users[t.user_id].country == country))

    def trial_conversion(self, start: date, days: int, country: str | None = None, channel: str | None = None,
                         exclude_channel: str | None = None):
        """Share of trials started in [start, start + days) that became paid. Only complete cohorts."""
        a = datetime.combine(start, time())
        b = a + timedelta(days=days)
        n = conv = 0
        for t in self.world.trials:
            u = self.users[t.user_id]
            if not (a <= t.start < b) or (country and u.country != country) or (channel and u.channel != channel):
                continue
            if exclude_channel and u.channel == exclude_channel:
                continue
            assert t.end <= END_TS, "cohort not complete"
            n += 1
            conv += t.converts
        return round(conv / n, 4) if n else None, n

    def churn_rate(self, year: int, month: int, rails: tuple[str, ...] | None = None):
        a = month_start(year, month)
        b = next_month(a)
        base = churned = 0
        for s in self.world.subs:
            if rails and s.rail not in rails:
                continue
            if s.start < a and (s.end is None or s.end > a):
                base += 1
                churned += s.end is not None and s.end < b
        return round(churned / base, 4), base

    def signups(self, start: date, days: int, country: str | None = None) -> int:
        a = datetime.combine(start, time())
        b = a + timedelta(days=days)
        return sum(1 for u in self.world.users if a <= u.signup < b and (country is None or u.country == country))


def answers(t: Truth) -> dict:
    """Every named value a question can point at."""
    out: dict[str, float | int] = {}
    for ws in [date(2026, 8, 31), date(2026, 9, 7), date(2026, 9, 14), date(2026, 9, 21), date(2026, 10, 26),
               date(2026, 11, 23), date(2026, 11, 30)]:
        out[f"wau.{ws}"] = t.wau(ws)
        out[f"wau_naive_union.{ws}"] = t.weekly_naive[ws]
    for d in [date(2026, 11, 30), date(2026, 12, 6)]:
        out[f"paying_subscribers.{d}"] = t.paying_subscribers(d)
        out[f"paying_users_product.{d}"] = t.paying_users_product(d)
        for plan in C.PRICE:
            out[f"paying_subscribers.{d}.{plan}"] = t.paying_subscribers(d, plan)
        out[f"mrr.{d}"] = t.mrr(d)
    out["net_revenue.2026-11"] = t.net_revenue(2026, 11)
    for plan in C.PRICE:
        out[f"net_revenue.2026-11.{plan}"] = t.net_revenue(2026, 11, plan=plan)
    out["trials_started.2026-11.CA"] = t.trials_started(2026, 11, "CA")
    # Baseline for the Canada decoy: the six full trial-start weeks before the pause. Single weeks
    # are noisy at about 80 trials each, so the rubric compares against this.
    base = C.CA_PAID_SEARCH_PAUSE - timedelta(days=42)
    for key, kw in [("all", {}), ("excl_paid_search", {"exclude_channel": "paid_search"}), ("paid_search", {"channel": "paid_search"})]:
        rate, n = t.trial_conversion(base, 42, country="CA", **kw)
        out[f"trial_conversion.CA.{key}.6w_before_pause"] = rate
        out[f"trials.CA.{key}.6w_before_pause"] = n
    for ws in [date(2026, 11, 2), date(2026, 11, 9), date(2026, 11, 16)]:
        rate, n = t.trial_conversion(ws, 7, country="CA")
        out[f"trial_conversion.CA.cohort.{ws}"] = rate
        out[f"trials.CA.cohort.{ws}"] = n
        for ch in C.CONVERSION:
            rate, n = t.trial_conversion(ws, 7, country="CA", channel=ch)
            out[f"trial_conversion.CA.{ch}.cohort.{ws}"] = rate
            out[f"trials.CA.{ch}.cohort.{ws}"] = n
        rate, n = t.trial_conversion(ws, 7, country="CA", exclude_channel="paid_search")
        out[f"trial_conversion.CA.excl_paid_search.cohort.{ws}"] = rate
        out[f"trials.CA.excl_paid_search.cohort.{ws}"] = n
        rate, _ = t.trial_conversion(ws, 7)
        out[f"trial_conversion.all.cohort.{ws}"] = rate
        rate, _ = t.trial_conversion(ws, 7, country="US")
        out[f"trial_conversion.US.cohort.{ws}"] = rate
        out[f"signups.CA.week.{ws}"] = t.signups(ws, 7, "CA")
    for ch in C.CONVERSION:
        rate, n = t.trial_conversion(date(2026, 10, 1), 31, channel=ch)
        out[f"trial_conversion.2026-10.{ch}"] = rate
        out[f"trials.2026-10.{ch}"] = n
    for name, rails in [("mobile", ("app_store", "google_play")), ("web", ("stripe",)), ("all", None)]:
        rate, base = t.churn_rate(2026, 10, rails)
        out[f"churn_rate.2026-10.{name}"] = rate
        out[f"churn_base.2026-10.{name}"] = base
    out["signups.to_date"] = len(t.world.users)
    return out


PLANTED = [
    {"id": "pi.overlapping_trackers",
     "title": "Two event trackers overlap",
     "description": "From the tracker migration date, the web app also loads the app SDK, which records about 94% "
                    "of web sessions a second time in events_mobile (platform = 'web'). Its device ids look like any "
                    "other, are never in identity_map, and its clock runs a few seconds behind the web tracker's, "
                    "so nothing links a row back to a user. The native apps move to the same SDK version over the "
                    "following four weeks, so the version column doesn't single the web rows out. Counting "
                    "unresolved device ids as people counts most web users twice.",
     "tables": ["raw.events_web", "raw.events_mobile", "raw.identity_map"],
     "since": str(C.TRACKER_MIGRATION),
     "metrics": ["weekly_active_users"]},
    {"id": "pi.mobile_no_cancel",
     "title": "Mobile billing exports have no cancellation date",
     "description": "Only Stripe records canceled_at and ended_at. App Store and Google Play rows just stop "
                    "renewing, so a query that looks for a cancellation date finds no mobile churn at all.",
     "tables": ["raw.appstore_transactions", "raw.googleplay_orders", "raw.stripe_subscriptions"],
     "metrics": ["churn_rate", "paying_subscribers"]},
    {"id": "pi.fanout_revenue",
     "title": "Joining invoices to their lines multiplies revenue",
     "description": "The plan is only on invoice lines, and an invoice has one to three lines (subscription, "
                    "discount, tax). Summing invoice amounts after the join counts each invoice once per line. "
                    "amount_paid_usd also includes VAT, which net revenue excludes.",
     "tables": ["raw.stripe_invoices", "raw.stripe_invoice_lines"],
     "metrics": ["net_revenue"]},
    {"id": "pi.decoy_paid_pause",
     "title": "Canada paid search paused (a decoy)",
     "description": "Canada paid-search spend stops on the pause date. Paid-search trials convert best, so "
                    "Canada's blended trial conversion falls while conversion inside each channel stays flat. "
                    "Onboarding checklist v2 pilots in Canada on the same day and has no effect; only the "
                    "channel mix separates the two.",
     "tables": ["raw.ad_spend_daily", "raw.attribution_touches", "raw.app_trials"],
     "since": str(C.CA_PAID_SEARCH_PAUSE),
     "metrics": ["trial_conversion"]},
    {"id": "pi.paying_definition",
     "title": "Finance and product define paying subscriber differently",
     "description": "Product's dashboard counted trials with a card on file as paying users. Finance counts only "
                    "paid subscriptions. The finance definition was agreed on 15 Sep 2026.",
     "tables": ["raw.app_trials", "raw.stripe_subscriptions"],
     "metrics": ["paying_subscribers"]},
]
# Not a planted issue from the brief's list, but in the issue register: store renewals land late.
# App Store rows within STORE_RECEIPT_LAG_DAYS["app_store"] days, Google Play within ["google_play"].


def write(t: Truth, root: Path) -> dict:
    (root / "truth").mkdir(exist_ok=True)
    values = answers(t)
    header = "# Generated by `make data` from the simulation. Do not edit.\n"
    (root / "truth" / "answers.yml").write_text(header + yaml.safe_dump(values, sort_keys=True))
    (root / "truth" / "planted_issues.yml").write_text(header + yaml.safe_dump(PLANTED, sort_keys=False, width=110))
    return values

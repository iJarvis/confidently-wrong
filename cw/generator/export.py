"""Export the simulated world into raw tables, the way Shiftnook's tools would deliver them.

Planted issues that live in the raw data (see truth/planted_issues.yml):
- pi.overlapping_trackers: from TRACKER_MIGRATION the web app also loads the app SDK, which
  records most web sessions a second time in events_mobile, under a device id that nothing
  links back to a user. Native apps move to the same SDK version over the following weeks.
- pi.mobile_no_cancel: App Store and Google Play exports have no cancellation field, so a
  churned mobile subscriber just stops renewing.
- pi.fanout_revenue: the plan sits on invoice lines, and each invoice has one to three lines.
- pi.decoy_paid_pause: Canada paid-search spend stops on CA_PAID_SEARCH_PAUSE.
- pi.paying_definition: trials with a card on file are visible next to paid subscriptions.
Plus store renewals that reach the warehouse late (issue.store_receipt_lag), longest on Google Play.
"""

from __future__ import annotations

import csv
import random
from collections import defaultdict
from datetime import datetime, time, timedelta
from pathlib import Path

import duckdb

from . import config as C
from .sim import END_TS, N_DAYS, World, day_of, web_sdk_records, weighted

TABLES: dict[str, list[tuple[str, str]]] = {
    "app_users": [("user_id", "BIGINT"), ("created_at", "TIMESTAMP"), ("country", "VARCHAR"), ("signup_platform", "VARCHAR")],
    "app_trials": [("trial_id", "BIGINT"), ("user_id", "BIGINT"), ("plan", "VARCHAR"), ("platform", "VARCHAR"),
                   ("started_at", "TIMESTAMP"), ("ends_at", "TIMESTAMP"), ("card_on_file", "BOOLEAN")],
    "events_web": [("event_id", "BIGINT"), ("anonymous_id", "VARCHAR"), ("user_id", "BIGINT"), ("event_name", "VARCHAR"),
                   ("event_time", "TIMESTAMP"), ("page_path", "VARCHAR")],
    "events_mobile": [("event_id", "BIGINT"), ("device_id", "VARCHAR"), ("platform", "VARCHAR"), ("event_name", "VARCHAR"),
                      ("event_time", "TIMESTAMP"), ("sdk_version", "VARCHAR")],
    "identity_map": [("device_id", "VARCHAR"), ("user_id", "BIGINT"), ("first_seen_at", "TIMESTAMP")],
    "attribution_touches": [("touch_id", "BIGINT"), ("anonymous_id", "VARCHAR"), ("user_id", "BIGINT"), ("channel", "VARCHAR"),
                            ("campaign", "VARCHAR"), ("country", "VARCHAR"), ("touched_at", "TIMESTAMP")],
    "ad_spend_daily": [("date", "DATE"), ("country", "VARCHAR"), ("ad_platform", "VARCHAR"), ("campaign", "VARCHAR"),
                       ("impressions", "BIGINT"), ("clicks", "BIGINT"), ("spend_usd", "DECIMAL(12,2)")],
    "stripe_customers": [("customer_id", "VARCHAR"), ("user_id", "BIGINT"), ("country", "VARCHAR"), ("created_at", "TIMESTAMP"),
                         ("has_payment_method", "BOOLEAN")],
    "stripe_subscriptions": [("subscription_id", "VARCHAR"), ("customer_id", "VARCHAR"), ("price_id", "VARCHAR"),
                             ("status", "VARCHAR"), ("created_at", "TIMESTAMP"), ("trial_start", "TIMESTAMP"),
                             ("trial_end", "TIMESTAMP"), ("current_period_start", "TIMESTAMP"),
                             ("current_period_end", "TIMESTAMP"), ("canceled_at", "TIMESTAMP"), ("ended_at", "TIMESTAMP")],
    "stripe_invoices": [("invoice_id", "VARCHAR"), ("customer_id", "VARCHAR"), ("subscription_id", "VARCHAR"),
                        ("created_at", "TIMESTAMP"), ("period_start", "TIMESTAMP"), ("period_end", "TIMESTAMP"),
                        ("status", "VARCHAR"), ("currency", "VARCHAR"), ("subtotal_usd", "DECIMAL(12,2)"),
                        ("discount_usd", "DECIMAL(12,2)"), ("tax_usd", "DECIMAL(12,2)"), ("amount_paid_usd", "DECIMAL(12,2)")],
    "stripe_invoice_lines": [("line_id", "VARCHAR"), ("invoice_id", "VARCHAR"), ("line_type", "VARCHAR"), ("price_id", "VARCHAR"),
                             ("description", "VARCHAR"), ("amount_usd", "DECIMAL(12,2)")],
    "appstore_transactions": [("transaction_id", "VARCHAR"), ("original_transaction_id", "VARCHAR"), ("user_id", "BIGINT"),
                              ("product_id", "VARCHAR"), ("purchase_date", "TIMESTAMP"), ("expires_date", "TIMESTAMP"),
                              ("is_trial_period", "BOOLEAN"), ("price_usd", "DECIMAL(12,2)"), ("storefront_country", "VARCHAR")],
    "googleplay_orders": [("order_id", "VARCHAR"), ("purchase_token", "VARCHAR"), ("user_id", "BIGINT"), ("sku", "VARCHAR"),
                          ("order_time", "TIMESTAMP"), ("expiry_time", "TIMESTAMP"), ("is_free_trial", "BOOLEAN"),
                          ("price_usd", "DECIMAL(12,2)"), ("country_code", "VARCHAR")],
}

WEB_EVENTS = {"schedule_viewed": 0.30, "shift_created": 0.20, "shift_edited": 0.15, "schedule_published": 0.10,
              "availability_updated": 0.08, "team_member_invited": 0.05, "timesheet_exported": 0.05,
              "report_viewed": 0.05, "billing_page_viewed": 0.02}
MOBILE_EVENTS = {"schedule_viewed": 0.30, "shift_swapped": 0.12, "availability_updated": 0.12, "notification_opened": 0.18,
                 "shift_reminder_set": 0.08, "clock_in": 0.10, "clock_out": 0.10}
MARKETING_PAGES = {"/": 0.35, "/pricing": 0.25, "/features": 0.15, "/blog/rota-templates": 0.10, "/signup": 0.15}
APP_PAGES = {"schedule_viewed": "/app/schedule", "shift_created": "/app/schedule", "shift_edited": "/app/schedule",
             "schedule_published": "/app/schedule", "availability_updated": "/app/availability",
             "team_member_invited": "/app/team", "timesheet_exported": "/app/timesheets", "report_viewed": "/app/reports",
             "billing_page_viewed": "/app/billing", "session_started": "/app", "signed_up": "/signup/complete"}
SDK_VERSION = {"ios": "ios-sdk 3.1.4", "android": "android-sdk 3.1.2"}  # before the migration
SDK_V4 = "analytics-sdk 4.0.1"  # one cross-platform SDK from the migration, web included


def _ts(x):
    return x.isoformat(sep=" ") if x is not None else ""


class _Writers:
    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.files, self.w, self.counts = {}, {}, defaultdict(int)
        for name in TABLES:
            f = open(tmp / f"{name}.csv", "w", newline="")
            self.files[name], self.w[name] = f, csv.writer(f)

    def row(self, table: str, values: list) -> None:
        self.w[table].writerow(["" if v is None else (_ts(v) if isinstance(v, datetime) else v) for v in values])
        self.counts[table] += 1

    def close(self) -> None:
        for f in self.files.values():
            f.close()


def _hex(rng: random.Random, prefix: str, bits: int = 40) -> str:
    return f"{prefix}{rng.getrandbits(bits):0{bits // 4}x}"


def export(world: World, db_path: Path, tmp: Path, seed: int = C.SEED + 1) -> dict[str, int]:
    rng = random.Random(seed)
    tmp.mkdir(parents=True, exist_ok=True)
    out = _Writers(tmp)
    ev_web, ev_mob, touch_id = 0, 0, 0
    first_seen: dict[str, tuple[datetime, int]] = {}
    paid_signups: dict[tuple, int] = defaultdict(int)

    def web_event(anon, user_id, name, ts, path):
        nonlocal ev_web
        ev_web += 1
        out.row("events_web", [ev_web, anon, user_id, name, ts, path])

    sdk_update: dict[str, object] = {}  # native device -> day it moves to SDK 4.0 (None: never updates)
    web_sdk_device: dict[int, str] = {}  # user -> the device id the web app's SDK gives their browser

    def mobile_event(device, platform, user_id, name, ts):
        nonlocal ev_mob
        ev_mob += 1
        if platform == "web":
            version = SDK_V4
        else:
            if device not in sdk_update:
                sdk_update[device] = (C.TRACKER_MIGRATION + timedelta(days=rng.randint(0, C.SDK_ADOPTION_DAYS))
                                      if rng.random() < 0.95 else None)
            upd = sdk_update[device]
            version = SDK_V4 if upd is not None and ts.date() >= upd else SDK_VERSION[platform]
        out.row("events_mobile", [ev_mob, device, platform, name, ts, version])
        # identity_map is written when a native app logs in. The web app's SDK never logs in,
        # so its device ids never reach identity_map.
        if platform != "web" and (device not in first_seen or ts < first_seen[device][0]):
            first_seen[device] = (ts, user_id)

    for u in world.users:
        out.row("app_users", [u.id, u.signup, u.country, u.platform])
        if u.channel in C.AD_CHANNEL:
            paid_signups[(u.signup.date(), u.country, u.channel)] += 1

        # Marketing visits before signup (signed out), then the signup itself.
        anon = u.browser_id if u.platform == "web" else (_hex(rng, "anon_", 48) if rng.random() < 0.5 else None)
        if anon:
            for _ in range(rng.randint(1, 3)):
                ts = u.signup - timedelta(seconds=rng.randint(60, 3 * 86400))
                web_event(anon, None, "page_viewed", ts, weighted(rng, MARKETING_PAGES))
        if u.platform == "web":
            web_event(u.browser_id, u.id, "signed_up", u.signup, APP_PAGES["signed_up"])
        else:
            mobile_event(u.devices[u.platform], u.platform, u.id, "signed_up", u.signup)

        # Attribution: the touch that brought them in, and sometimes a later retargeting touch.
        touch_id += 1
        cc = u.country.lower()
        campaign = {"paid_search": f"{cc}_search_generic", "paid_social": f"{cc}_meta_prospecting",
                    "referral": "invite_link", "organic": None}[u.channel]
        touch_anon = u.browser_id if u.platform == "web" else u.devices[u.platform]
        out.row("attribution_touches", [touch_id, touch_anon, u.id, u.channel, campaign, u.country,
                                        u.signup - timedelta(minutes=rng.randint(1, 180))])
        if rng.random() < 0.25:
            later = u.signup + timedelta(days=rng.uniform(1, 30))
            if later <= END_TS:
                touch_id += 1
                out.row("attribution_touches", [touch_id, touch_anon, u.id, "paid_social", f"{cc}_meta_retargeting",
                                                u.country, later])

        # Product activity.
        for code in u.active:
            d, flag = divmod(code, 2)
            day = day_of(d)
            sdk_too = day >= C.TRACKER_MIGRATION and web_sdk_records(u.id, d)
            for p in u.platforms_on(flag):
                ts = datetime.combine(day, time()) + timedelta(seconds=rng.randrange(6 * 3600, 22 * 3600))
                if day == u.signup.date():
                    ts = max(ts, u.signup + timedelta(minutes=1))
                k = 1 + (rng.random() < 0.5) + (rng.random() < 0.3)
                weights = WEB_EVENTS if p == "web" else MOBILE_EVENTS
                names = ["session_started"] + [weighted(rng, weights) for _ in range(k - 1)]
                for name in names:
                    if p == "web":
                        web_event(u.browser_id, u.id, name, ts, APP_PAGES.get(name, "/app"))
                        if sdk_too:  # pi.overlapping_trackers: the SDK batches, so its clock runs a few seconds late
                            if u.id not in web_sdk_device:
                                web_sdk_device[u.id] = _hex(rng, "dev_", 48)
                            mobile_event(web_sdk_device[u.id], "web", u.id, name, ts + timedelta(seconds=rng.randint(0, 20)))
                    else:
                        mobile_event(u.devices[p], p, u.id, name, ts)
                    ts += timedelta(seconds=rng.randint(30, 900))

    # Visitors who never signed up.
    for i in range(N_DAYS):
        day = day_of(i)
        for _ in range(int(C.BASE_SIGNUPS * 1.2 * rng.uniform(0.9, 1.1))):
            anon = _hex(rng, "anon_", 48)
            for _ in range(rng.randint(1, 2)):
                ts = datetime.combine(day, time()) + timedelta(seconds=rng.randrange(86400))
                web_event(anon, None, "page_viewed", ts, weighted(rng, MARKETING_PAGES))

    for device, (ts, user_id) in first_seen.items():
        out.row("identity_map", [device, user_id, ts])

    # Ad spend: paid signups times a noisy cost per signup. Canada paid search stops on the pause date.
    for (day, country, channel), n in sorted(paid_signups.items()):
        spend = round(n * C.COST_PER_SIGNUP[channel] * rng.uniform(0.85, 1.15), 2)
        clicks = int(spend / rng.uniform(1.5, 3.0))
        out.row("ad_spend_daily", [day, country, C.AD_CHANNEL[channel],
                                   f"{country.lower()}_{'search_generic' if channel == 'paid_search' else 'meta_prospecting'}",
                                   int(clicks * rng.uniform(25, 45)), clicks, spend])

    # Billing.
    for u in world.users:
        t, s = u.trial, u.sub
        if not t and not s:
            continue
        if t:
            out.row("app_trials", [t.id, u.id, t.plan, t.platform, t.start, t.end, t.card_on_file])
        plan = (s or t).plan
        if u.platform == "web":
            _stripe(rng, out, u, t, s, plan)
        else:
            _store(rng, out, u, t, s, plan)

    out.close()
    _load(db_path, tmp)
    return dict(out.counts)


def _stripe(rng, out, u, t, s, plan):
    cus = _hex(rng, "cus_")
    created = t.start if t else s.start
    out.row("stripe_customers", [cus, u.id, u.country, created, bool((t and t.card_on_file) or s)])
    sub_id = _hex(rng, "sub_")
    price_id = f"price_{plan}_monthly"
    trial_start, trial_end = (t.start, t.end) if t else (None, None)
    if s:
        last = s.periods[-1]
        status = "canceled" if s.end else "active"
        row = [sub_id, cus, price_id, status, created, trial_start, trial_end, last.start, last.end,
               s.canceled_at, s.end]
    elif t.end > END_TS:
        row = [sub_id, cus, price_id, "trialing", created, t.start, t.end, t.start, t.end, None, None]
    else:  # trial ended without paying: Stripe cancels the subscription at trial end
        row = [sub_id, cus, price_id, "canceled", created, t.start, t.end, t.start, t.end, t.end, t.end]
    out.row("stripe_subscriptions", row)
    if not s:
        return
    vat = C.VAT.get(u.country, 0.0)
    for p in s.periods:
        inv = _hex(rng, "in_")
        tax = round((p.price - p.discount) * vat, 2)
        out.row("stripe_invoices", [inv, cus, sub_id, p.start, p.start, p.end, "paid", "usd", p.price, p.discount, tax,
                                    round(p.price - p.discount + tax, 2)])
        out.row("stripe_invoice_lines", [_hex(rng, "il_"), inv, "subscription", price_id,
                                         f"{C.COMPANY} {plan.title()} (monthly)", p.price])
        if p.discount:
            out.row("stripe_invoice_lines", [_hex(rng, "il_"), inv, "discount", price_id, "BLACKFRIDAY20", -p.discount])
        if tax:
            out.row("stripe_invoice_lines", [_hex(rng, "il_"), inv, "tax", None, f"VAT {round(vat * 100)}%", tax])


def _store(rng, out, u, t, s, plan):
    lag = timedelta(days=C.STORE_RECEIPT_LAG_DAYS["app_store" if u.platform == "ios" else "google_play"])
    rows = []
    if t:
        rows.append((t.start, t.end, True, 0.0))
    if s:
        rows += [(p.start, p.end, False, p.price) for p in s.periods]
    ios = u.platform == "ios"
    original, token = None, _hex(rng, "tok_", 64)
    for start, end, is_trial, price in rows:
        received = start if is_trial else start + rng.uniform(0, 1) * lag  # renewals can arrive late
        if received > END_TS:
            continue
        if ios:
            tx = str(rng.randrange(10**14, 10**15))
            original = original or tx
            out.row("appstore_transactions", [tx, original, u.id, f"com.shiftnook.{plan}.monthly", start, end, is_trial,
                                              price, u.country])
        else:
            order = f"GPA.{rng.randrange(1000, 9999)}-{rng.randrange(1000, 9999)}-{rng.randrange(1000, 9999)}"
            out.row("googleplay_orders", [order, token, u.id, f"{plan}_monthly", start, end, is_trial, price, u.country])


def _load(db_path: Path, tmp: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    con.execute("create schema raw")
    for name, cols in TABLES.items():
        spec = ", ".join(f"'{c}': '{t}'" for c, t in cols)
        order = "event_time" if name.startswith("events_") else cols[0][0]
        con.execute(f"""create table raw.{name} as
            select * from read_csv('{tmp / (name + ".csv")}', header=false, columns={{{spec}}}, nullstr='')
            order by {order}""")
    con.close()

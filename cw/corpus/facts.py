"""Numbers the corpus may state, each from a named method a checker can call again.

Facts extends the answer key's Truth with daily aggregates (signups, trials and revenue by country, channel and
platform), the naive counts the company used before its corrections, and warehouse lookups: ad spend, the invoice
join that double counts, the weekly actives the marts show, and the refunds finance subtracts from net revenue since
1 Nov (cw/corpus/world.py). Each method also says when its number became knowable, so a document can't quote
a figure before the data for it had landed.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

import duckdb

from cw.generator import config as C
from cw.generator.truth import Truth, week_start

END_TS = datetime.combine(C.END + timedelta(days=1), time())
STORE_LAG = max(C.STORE_RECEIPT_LAG_DAYS.values())


def _d(x) -> date:
    return x if isinstance(x, date) else date.fromisoformat(x)


class Facts(Truth):
    def __init__(self, world, raw_db: Path, modeled_db: Path | None = None):
        super().__init__(world)
        self.raw_db = raw_db
        self.modeled_db = modeled_db
        self._con = None
        self._mcon = None
        self.signups_d: dict[date, Counter] = defaultdict(Counter)
        for u in world.users:
            self.signups_d[u.signup.date()][(u.country, u.channel, u.platform)] += 1
        self.trials_d: dict[date, Counter] = defaultdict(Counter)
        self.converted_d: dict[date, Counter] = defaultdict(Counter)
        for t in world.trials:
            u = self.users[t.user_id]
            k = (u.country, u.channel, t.platform)
            self.trials_d[t.start.date()][k] += 1
            self.converted_d[t.start.date()][k] += t.converts
        self.revenue_d: dict[date, Counter] = defaultdict(Counter)
        for s in world.subs:
            for p in s.periods:
                self.revenue_d[p.start.date()][(s.rail, s.plan)] += p.price - p.discount
        # Refunds, by the day they were issued. Full refunds, so the net part is the invoice's net.
        self.refund_d: dict[date, Counter] = defaultdict(Counter)
        if self.con.execute("select count(*) from information_schema.tables where table_schema = 'raw' "
                            "and table_name = 'stripe_refunds'").fetchone()[0]:
            for d, plan, net in self.con.execute("""
                    select cast(r.created_at as date), regexp_extract(l.price_id, 'price_(\\w+)_monthly', 1),
                           i.subtotal_usd - i.discount_usd
                    from raw.stripe_refunds r join raw.stripe_invoices i using (invoice_id)
                    join raw.stripe_invoice_lines l on l.invoice_id = i.invoice_id and l.line_type = 'subscription'
                    where r.status = 'succeeded'""").fetchall():
                self.refund_d[d][("stripe", plan)] += float(net)

    # --- plumbing ------------------------------------------------------------------------------------------------
    @property
    def con(self):
        if self._con is None:
            self._con = duckdb.connect(str(self.raw_db), read_only=True)
        return self._con

    @property
    def mcon(self):
        if self._mcon is None:
            self._mcon = duckdb.connect(str(self.modeled_db), read_only=True)
        return self._mcon

    @staticmethod
    def _match(key, country=None, channel=None, platform=None) -> bool:
        c, ch, p = key
        return (country is None or c == country) and (channel is None or ch == channel) and (platform is None or p == platform)

    def _sum(self, table, start, days, **f) -> float:
        start = _d(start)
        return sum(n for i in range(days) for k, n in table.get(start + timedelta(days=i), {}).items() if self._match(k, **f))

    # --- acquisition and trials ----------------------------------------------------------------------------------
    def signups_by(self, start, days, country=None, channel=None, platform=None) -> int:
        return int(self._sum(self.signups_d, start, days, country=country, channel=channel, platform=platform))

    def trials_by(self, start, days, country=None, channel=None, platform=None) -> int:
        return int(self._sum(self.trials_d, start, days, country=country, channel=channel, platform=platform))

    def conversion(self, start, days, country=None, channel=None, platform=None) -> float | None:
        """Trial-to-paid for trials started in the window. Only asked for once every trial in it has ended."""
        n = self._sum(self.trials_d, start, days, country=country, channel=channel, platform=platform)
        conv = self._sum(self.converted_d, start, days, country=country, channel=channel, platform=platform)
        return round(conv / n, 4) if n else None

    def spend(self, start, days, country=None, channel=None) -> float:
        start = _d(start)
        q = "select coalesce(sum(spend_usd), 0) from raw.ad_spend_daily where date >= ? and date < ?"
        args: list = [start, start + timedelta(days=days)]
        if country:
            q += " and country = ?"
            args.append(country)
        if channel:
            q += " and ad_platform = ?"
            args.append(C.AD_CHANNEL[channel])
        return round(float(self.con.execute(q, args).fetchone()[0]), 2)

    def cost_per_signup(self, start, days, channel, country=None) -> float | None:
        n = self.signups_by(start, days, country=country, channel=channel)
        return round(self.spend(start, days, country=country, channel=channel) / n, 2) if n else None

    # --- engagement ----------------------------------------------------------------------------------------------
    def wau_at(self, ws) -> int:
        return self.wau(_d(ws))

    def wau_naive(self, ws) -> int:
        """The count growth reported until 20 Oct: web user ids plus mobile device ids, so people on two trackers
        count twice, and after the 14 Sep tracker migration most web users do."""
        return self.weekly_naive[_d(ws)]

    def wau_mart(self, ws) -> int:
        """What the weekly actives mart shows. From 2 Nov it misses iOS events from SDK 4.1.0 (cw/corpus/world.py)."""
        return self.mcon.execute("select count(distinct user_id) from marts.fct_activity_weekly where week_start = ?",
                                 [_d(ws)]).fetchone()[0]

    # --- subscriptions and revenue -------------------------------------------------------------------------------
    def paying_at(self, d, plan=None) -> int:
        return self.paying_subscribers(_d(d), plan)

    def paying_product_at(self, d) -> int:
        """Growth's retired 'paying users': paid subscriptions plus trials with a card on file."""
        return self.paying_users_product(_d(d))

    def mrr_at(self, d, plan=None) -> float:
        return self.mrr(_d(d), plan)

    def refunds_between(self, start, days, rail=None, plan=None) -> float:
        start = _d(start)
        return round(sum(v for i in range(days) for (r, p), v in self.refund_d.get(start + timedelta(days=i), {}).items()
                         if (rail is None or r == rail) and (plan is None or p == plan)), 2)

    def revenue_between(self, start, days, rail=None, plan=None) -> float:
        """Net revenue as finance counts it: periods that started in the window, less refunds issued in it."""
        start = _d(start)
        total = sum(v for i in range(days) for (r, p), v in self.revenue_d.get(start + timedelta(days=i), {}).items()
                    if (rail is None or r == rail) and (plan is None or p == plan))
        return round(total - self.refunds_between(start, days, rail, plan), 2)

    def revenue_month(self, year, month, plan=None, rail=None) -> float:
        a = date(year, month, 1)
        days = (date(year + (month == 12), month % 12 + 1, 1) - a).days
        return round(self.net_revenue(year, month, plan=plan, rail=rail) - self.refunds_between(a, days, rail, plan), 2)

    def churn_month(self, year, month, rails=None) -> float:
        return self.churn_rate(year, month, tuple(rails) if rails else None)[0]

    def stripe_fanout(self, year, month) -> float:
        """The double count: summing amount_paid_usd after joining invoices to their lines (and keeping VAT)."""
        a = date(year, month, 1)
        b = date(year + (month == 12), month % 12 + 1, 1)
        q = ("select coalesce(sum(i.amount_paid_usd), 0) from raw.stripe_invoices i "
             "join raw.stripe_invoice_lines l on l.invoice_id = i.invoice_id "
             "where i.status = 'paid' and i.created_at >= ? and i.created_at < ?")
        return round(float(self.con.execute(q, [a, b]).fetchone()[0]), 2)

    # --- experiments ----------------------------------------------------------------------------------------------
    @staticmethod
    def arm(user_id: int, salt: str) -> str:
        """A stable 50/50 split. Nothing in the simulation depends on it, so every true effect is zero."""
        import hashlib
        return "b" if hashlib.sha256(f"{salt}:{user_id}".encode()).digest()[0] & 1 else "a"

    def exp_count(self, what: str, start, days, salt: str, arm: str, country=None, platform=None) -> int:
        """Signups, trials or converted trials among users who signed up in the window, by experiment arm."""
        start = _d(start)
        a, b = datetime.combine(start, time()), datetime.combine(start + timedelta(days=days), time())
        n = 0
        for u in self.world.users:
            if not (a <= u.signup < b) or (country and u.country != country) or (platform and u.platform != platform):
                continue
            if self.arm(u.id, salt) != arm:
                continue
            if what == "signups":
                n += 1
            elif what == "trials":
                n += u.trial is not None
            elif what == "converted":
                n += bool(u.trial and u.trial.converts)
        return n

    def exp_rate(self, what: str, start, days, salt: str, arm: str, country=None, platform=None) -> float | None:
        base = "signups" if what == "trials" else "trials"
        den = self.exp_count(base, start, days, salt, arm, country, platform)
        return round(self.exp_count(what, start, days, salt, arm, country, platform) / den, 4) if den else None

    def mobile_cancellations(self, year, month) -> int:
        """Store subscriptions with a cancellation date in the month. Always 0: the store exports have none."""
        return 0

    # --- derived ---------------------------------------------------------------------------------------------------
    def change(self, method: str, a: dict, b: dict) -> float | None:
        """Relative change from a to b of the same method."""
        va, vb = getattr(self, method)(**a), getattr(self, method)(**b)
        return round(vb / va - 1, 4) if va else None

    def ratio(self, num: str, num_args: dict, den: str, den_args: dict) -> float | None:
        a, b = getattr(self, num)(**num_args), getattr(self, den)(**den_args)
        return round(a / b, 4) if b else None

    def const(self, name: str, value):
        """A number the company chose (a price, a discount, a target), not something measured."""
        return value

    # --- when each number became knowable ------------------------------------------------------------------------
    def knowable(self, method: str, args: dict) -> date | None:
        """The first day a document could quote this number. None for constants."""
        if method == "const":
            return None
        if method in ("change", "ratio"):
            parts = [(args["method"], args["a"]), (args["method"], args["b"])] if method == "change" else \
                [(args["num"], args["num_args"]), (args["den"], args["den_args"])]
            return max(d for d in (self.knowable(m, a) for m, a in parts) if d)
        if method in ("signups_by", "trials_by", "spend", "cost_per_signup", "revenue_between", "refunds_between"):
            end = _d(args["start"]) + timedelta(days=args["days"])
            return end + timedelta(days=STORE_LAG if method == "revenue_between" else 0)
        if method == "conversion":
            # Trials last C.TRIAL_DAYS, then the store charge can take STORE_LAG days to land.
            return _d(args["start"]) + timedelta(days=args["days"] + C.TRIAL_DAYS + STORE_LAG)
        if method in ("wau_at", "wau_naive", "wau_mart"):
            return _d(args["ws"]) + timedelta(days=7)
        if method in ("paying_at", "paying_product_at", "mrr_at"):
            return _d(args["d"]) + timedelta(days=1 + STORE_LAG)
        if method in ("exp_count", "exp_rate"):
            extra = C.TRIAL_DAYS + STORE_LAG if args["what"] == "converted" else 0
            return _d(args["start"]) + timedelta(days=args["days"] + extra)
        if method in ("revenue_month", "churn_month", "stripe_fanout", "mobile_cancellations"):
            y, m = args["year"], args["month"]
            return date(y + (m == 12), m % 12 + 1, 1) + timedelta(days=STORE_LAG)
        raise KeyError(method)


def weeks() -> list[date]:
    """Every full Monday-to-Sunday week of data."""
    out, ws = [], week_start(C.START)
    while ws + timedelta(days=6) <= C.END:
        out.append(ws)
        ws += timedelta(days=7)
    return out

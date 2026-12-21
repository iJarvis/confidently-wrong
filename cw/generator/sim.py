"""Simulate Shiftnook's users, trials, subscriptions and activity.

The simulation is the ground truth. `export.py` turns it into raw tables, and that is
where the planted issues come in. Gold answers are computed from these objects, never
from SQL on the warehouse.
"""

from __future__ import annotations

import calendar
import math
import random
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from . import config as C

N_DAYS = (C.END - C.START).days + 1
END_TS = datetime.combine(C.END, time(23, 59, 59))

# Daily chance of being active, by lifecycle state (estimates).
P_TRIAL = 0.65
P_PAID = {"pro": 0.50, "team": 0.55}
P_AFTER_CHURN = 0.03
P_FREE = [(7, 0.35), (46, 0.04), (10**6, 0.008)]  # (days since signup below, chance)
SECONDARY_SHARE = 0.25
SECONDARY_DAY_SHARE = 0.40


def web_sdk_records(user_id: int, day: int) -> bool:
    """Whether the new SDK also recorded this user's web session on this day (pi.overlapping_trackers).

    A fixed hash, so the export and the answer key agree without sharing a random stream.
    """
    x = (user_id * 0x9E3779B97F4A7C15 + day * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    x = ((x ^ (x >> 31)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    return (x >> 11) / float(1 << 53) < C.WEB_SDK_OVERLAP


def day_index(d: date) -> int:
    return (d - C.START).days


def day_of(i: int) -> date:
    return C.START + timedelta(days=i)


def add_month(ts: datetime) -> datetime:
    y, m = (ts.year + 1, 1) if ts.month == 12 else (ts.year, ts.month + 1)
    return ts.replace(year=y, month=m, day=min(ts.day, calendar.monthrange(y, m)[1]))


def weighted(rng: random.Random, weights: dict):
    r, acc = rng.random(), 0.0
    for key, w in weights.items():
        acc += w
        if r < acc:
            return key
    return key


@dataclass
class Trial:
    id: int
    user_id: int
    plan: str
    platform: str
    start: datetime
    end: datetime
    card_on_file: bool
    converts: bool  # decided at start; only realized if the trial ends by END


@dataclass
class Period:
    start: datetime
    end: datetime
    price: float
    discount: float


@dataclass
class Sub:
    id: int
    user_id: int
    plan: str
    platform: str
    start: datetime
    trial_id: int | None = None
    periods: list[Period] = field(default_factory=list)
    end: datetime | None = None          # paid access ended; None means still paying at END
    canceled_at: datetime | None = None  # when the cancel was clicked (web only)

    @property
    def rail(self) -> str:
        return C.RAIL[self.platform]

    def active_at(self, ts: datetime) -> bool:
        return self.start <= ts and (self.end is None or self.end > ts)


@dataclass
class User:
    id: int
    signup: datetime
    country: str
    platform: str
    channel: str
    browser_id: str
    secondary: str | None = None
    devices: dict = field(default_factory=dict)  # mobile platform -> device id
    trial: Trial | None = None
    sub: Sub | None = None
    active: list[int] = field(default_factory=list)  # day * 2 + (1 if secondary platform too)

    def platforms_on(self, flag: int) -> list[str]:
        return [self.platform, self.secondary] if flag and self.secondary else [self.platform]


@dataclass
class World:
    users: list[User]
    trials: list[Trial]
    subs: list[Sub]


def _renew(rng: random.Random, sub: Sub) -> None:
    price = C.PRICE[sub.plan]
    ps, first = sub.start, True
    while ps <= END_TS:
        pe = add_month(ps)
        discount = 0.0
        if first and sub.platform == "web" and C.BF_PROMO[0] <= ps.date() <= C.BF_PROMO[1]:
            discount = round(price * C.BF_DISCOUNT, 2)
        sub.periods.append(Period(ps, pe, price, discount))
        first = False
        if pe > END_TS:
            return
        if rng.random() < C.MONTHLY_CHURN[sub.plan]:
            sub.end = pe
            if sub.platform == "web":
                sub.canceled_at = max(ps + timedelta(hours=1), pe - timedelta(days=rng.uniform(1, 20)))
            return
        ps = pe


def _sample_days(rng: random.Random, a: int, b: int, p: float, out: list[int]) -> None:
    """Append active day indices in [a, b] with daily chance p, using geometric gaps."""
    if p <= 0 or a > b:
        return
    lg = math.log(1 - p)
    i = a - 1
    while True:
        i += int(math.log(1 - rng.random()) / lg) + 1
        if i > b:
            return
        out.append(i)


def _activity(rng: random.Random, u: User) -> None:
    last = N_DAYS - 1
    s0 = day_index(u.signup.date())
    covered: list[tuple[int, int, float]] = []
    if u.trial:
        covered.append((day_index(u.trial.start.date()), min(day_index(u.trial.end.date()) - 1, last), P_TRIAL))
    if u.sub:
        a = day_index(u.sub.start.date())
        b = day_index(u.sub.end.date()) - 1 if u.sub.end else last
        covered.append((a, min(b, last), P_PAID[u.sub.plan]))
        if u.sub.end:
            e = day_index(u.sub.end.date())
            covered.append((e, min(e + 29, last), P_AFTER_CHURN))
    covered.sort()

    days: list[int] = []
    cursor = s0
    for a, b, p in covered + [(last + 1, last, 0.0)]:
        # free days in [cursor, a - 1], with chance falling as the signup ages
        lo = cursor
        for limit, pf in P_FREE:
            hi = min(a - 1, s0 + limit - 1)
            if lo <= hi:
                _sample_days(rng, lo, hi, pf, days)
                lo = hi + 1
        _sample_days(rng, max(a, cursor), b, p, days)
        cursor = max(cursor, b + 1)
    days.sort()
    for d in days:
        flag = 1 if u.secondary and rng.random() < SECONDARY_DAY_SHARE else 0
        u.active.append(d * 2 + flag)


def simulate(seed: int = C.SEED) -> World:
    rng = random.Random(seed)
    users: list[User] = []
    trials: list[Trial] = []
    subs: list[Sub] = []
    uid, tid, sid = 100000, 0, 0

    for i in range(N_DAYS):
        d = day_of(i)
        lam = C.BASE_SIGNUPS * (1 + C.DAILY_GROWTH) ** i * C.WEEKDAY_FACTOR[d.weekday()]
        n = max(0, round(rng.gauss(lam, math.sqrt(lam))))
        for _ in range(n):
            country = weighted(rng, C.COUNTRIES)
            channel = weighted(rng, C.CHANNEL_MIX_BY_COUNTRY.get(country, C.CHANNEL_MIX))
            if country == "CA" and channel == "paid_search" and d >= C.CA_PAID_SEARCH_PAUSE:
                if rng.random() < C.CA_PAUSE_SHIFT_TO_ORGANIC:
                    channel = "organic"
                else:
                    continue  # the ad never ran, so this person never signed up
            platform = weighted(rng, C.PLATFORMS)
            uid += 1
            signup = datetime.combine(d, time()) + timedelta(seconds=rng.randrange(86400))
            u = User(uid, signup, country, platform, channel, browser_id=f"anon_{rng.getrandbits(48):012x}")
            if rng.random() < SECONDARY_SHARE:
                u.secondary = ("ios" if rng.random() < 0.6 else "android") if platform == "web" else "web"
            for p in {platform, u.secondary} - {"web", None}:
                u.devices[p] = f"dev_{rng.getrandbits(48):012x}"

            trial_start = signup + timedelta(minutes=rng.randint(2, 90))
            if rng.random() < C.TRIAL_RATE and trial_start <= END_TS:
                tid += 1
                plan = weighted(rng, C.PLAN_MIX)
                card = True if platform != "web" else rng.random() < C.WEB_CARD_ON_FILE
                start = trial_start
                p_conv = C.CONVERSION[channel] * C.CONV_FACTOR[(platform, card)]
                t = Trial(tid, uid, plan, platform, start, start + timedelta(days=C.TRIAL_DAYS), card, rng.random() < p_conv)
                u.trial = t
                trials.append(t)
                if t.converts and t.end <= END_TS:
                    sid += 1
                    u.sub = Sub(sid, uid, plan, platform, t.end, trial_id=t.id)
            elif rng.random() < C.DIRECT_UPGRADE_RATE:
                start = signup + timedelta(days=rng.uniform(3, 60))
                if start <= END_TS:
                    sid += 1
                    u.sub = Sub(sid, uid, weighted(rng, C.PLAN_MIX), platform, start)
            if u.sub:
                _renew(rng, u.sub)
                subs.append(u.sub)
            _activity(rng, u)
            users.append(u)
    return World(users, trials, subs)

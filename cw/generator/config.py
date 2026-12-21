"""Settings for the Shiftnook simulation.

Shiftnook is a fictional team-scheduling app. Every number here is made up.
"""

from datetime import date

SEED = 20261207

COMPANY = "Shiftnook"
PRODUCT = "a team-scheduling app for shift-based teams"

START = date(2026, 5, 4)   # Monday, first day of data
END = date(2026, 12, 6)    # Sunday, last full day of data
AS_OF = date(2026, 12, 7)  # "today" for every question

# Signups per day before weekday and growth effects (estimate of a small product-led app).
BASE_SIGNUPS = 300
DAILY_GROWTH = 0.0008
WEEKDAY_FACTOR = [1.10, 1.12, 1.10, 1.05, 0.95, 0.82, 0.86]  # Mon..Sun

COUNTRIES = {"US": 0.34, "CA": 0.14, "GB": 0.12, "DE": 0.10, "FR": 0.08, "AU": 0.08, "NL": 0.07, "SE": 0.07}
VAT = {"GB": 0.20, "DE": 0.19, "FR": 0.20, "NL": 0.21, "SE": 0.25}

PLATFORMS = {"web": 0.55, "ios": 0.28, "android": 0.17}
RAIL = {"web": "stripe", "ios": "app_store", "android": "google_play"}

CHANNEL_MIX = {"paid_search": 0.30, "paid_social": 0.25, "organic": 0.30, "referral": 0.15}
CHANNEL_MIX_BY_COUNTRY = {"CA": {"paid_search": 0.50, "paid_social": 0.15, "organic": 0.25, "referral": 0.10}}

# Trial-to-paid conversion by first-touch channel. Constant over time: nothing in the
# product changes conversion inside a channel.
CONVERSION = {"paid_search": 0.30, "referral": 0.20, "organic": 0.12, "paid_social": 0.09}
# Multipliers by platform and card on file (web trials may start without a card).
CONV_FACTOR = {("web", True): 1.20, ("web", False): 0.45, ("ios", True): 1.0, ("android", True): 1.0}
WEB_CARD_ON_FILE = 0.55

TRIAL_RATE = 0.45
TRIAL_DAYS = 7
DIRECT_UPGRADE_RATE = 0.02  # free users who later buy without a trial

PLAN_MIX = {"pro": 0.75, "team": 0.25}
PRICE = {"pro": 15.00, "team": 49.00}
MONTHLY_CHURN = {"pro": 0.06, "team": 0.04}

# Business events.
TRACKER_MIGRATION = date(2026, 9, 14)   # every client moves to analytics SDK 4.0; the web app also loads it
WEB_SDK_OVERLAP = 0.94                  # share of web sessions the new SDK also records (the rest only in events_web)
SDK_ADOPTION_DAYS = 28                  # native app users update to SDK 4.0 over about four weeks
CA_PAID_SEARCH_PAUSE = date(2026, 11, 16)  # Q4 budget for Canada paid search runs out
# Onboarding checklist v2 has no real effect. It pilots in Canada on the same day the paid-search
# pause starts, then reaches every country two weeks later, so its timing fits the drop as well as the pause.
ONBOARDING_V2 = date(2026, 11, 16)
ONBOARDING_V2_PILOT = ["CA"]
ONBOARDING_V2_GLOBAL = date(2026, 11, 30)
CA_PAUSE_SHIFT_TO_ORGANIC = 0.10        # share of would-be paid-search signups who arrive anyway
BF_PROMO = (date(2026, 11, 27), date(2026, 11, 30))  # 20% off the first paid month on web
BF_DISCOUNT = 0.20

# Paid store periods reach the warehouse late: App Store within 3 days, Google Play within 7
# (its rows come from Play Console reports). Trial rows arrive at once.
STORE_RECEIPT_LAG_DAYS = {"app_store": 3, "google_play": 7}

COST_PER_SIGNUP = {"paid_search": 38.0, "paid_social": 30.0}
AD_CHANNEL = {"paid_search": "google_search", "paid_social": "meta"}

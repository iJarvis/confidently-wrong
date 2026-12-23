"""Documents that are mostly words: incident reviews, meeting notes, data-channel threads, notes on systems outside
the warehouse, and the ordinary paperwork of a small company.

None of these state measured numbers about the business, so none can contradict the warehouse. Some still mislead
the way real ones do: an incident that sounds like today's problem but was fixed months ago, a thread answered with
a definition that was later retired, a meeting that blames the wrong launch.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

from cw.generator import config as C

from .doc import Doc
from .kinds_metrics import COUNTRY_NAMES, PAYING_AGREED, WAU_FIXED, dm

ROLES = {
    "growth": ["role.growth_lead", "role.growth_analyst"],
    "finance": ["role.finance_lead", "role.finance_analyst"],
    "data": ["role.data_lead", "role.analytics_engineer"],
    "product": ["role.product_lead", "role.product_designer"],
    "engineering": ["role.engineering_lead", "role.mobile_engineer", "role.backend_engineer"],
    "support": ["role.customer_success_lead", "role.support_agent"],
    "marketing": ["role.content_marketer", "role.growth_lead"],
    "people": ["role.people_lead", "role.recruiter"],
    "it": ["role.it_admin"],
    "office": ["role.office_manager"],
    "sales": ["role.sales_lead", "role.account_executive"],
}
FEATURES = ["shift swaps", "availability", "time-off requests", "the rota builder", "open shifts", "clock-in",
            "team chat", "labour cost forecast", "templates", "the iOS widget", "notifications", "the manager app",
            "break planning", "multi-site rotas", "payroll export", "the Android tablet view"]
VENDORS = ["Zendesk", "HubSpot", "Typeform", "Gusto", "Notion", "Linear", "Figma", "1Password", "Google Workspace",
           "Okta", "Datadog", "Sentry", "Fivetran", "dbt Cloud", "Metabase", "Slack", "Loom", "Calendly"]
CITIES = ["Toronto", "London", "Berlin", "Austin", "Melbourne", "Amsterdam", "Stockholm", "Lyon"]
CUSTOMERS = ["a café group with nine sites", "a care home in Leeds", "a hardware store chain", "a hotel in Lyon",
             "a climbing gym", "a pharmacy group", "a bakery with two kitchens", "a cinema", "a student-run bar",
             "a veterinary practice", "a dental clinic", "a bike shop", "a ski school", "a grocery co-op"]


def _pick(rng, xs, k):
    return rng.sample(xs, min(k, len(xs)))


def _people(rng, *teams):
    pool = [r for t in teams for r in ROLES[t]]
    return ", ".join(r.removeprefix("role.").replace("_", " ") for r in dict.fromkeys(_pick(rng, pool, rng.randint(2, 4))))


# --- incidents --------------------------------------------------------------------------------------------------------

INCIDENTS = [
    ("Stripe webhooks delayed", ["revenue", "data_platform"], "raw.stripe_invoices",
     "Stripe webhook deliveries queued for about {h} hours after a certificate rotation on our side, so invoices "
     "created that morning reached the warehouse late. Stripe retried every event. By the evening every invoice was "
     "in, and a reconciliation against the Stripe dashboard matched to the cent."),
    ("iOS events sent twice after a hotfix", ["engagement", "data_platform"], "raw.events_mobile",
     "The 4.0.1 iOS hotfix retried event uploads without waiting for the server's reply, so for about {h} hours some "
     "events arrived twice. Ingestion now drops duplicate event ids, and we deleted the duplicates from "
     "events_mobile the next day. Weekly actives were never affected, because they count devices, not events."),
    ("Google Play report job failed", ["subscriptions", "data_platform"], "raw.googleplay_orders",
     "The job that loads Play Console reports failed for two nights after Google changed a column header. Orders for "
     "those days arrived when we reran it. This is separate from the normal week-long lag of Play reports, which is "
     "still there."),
    ("App Store receipts delayed during an Apple outage", ["subscriptions", "data_platform"], "raw.appstore_transactions",
     "During Apple's server notification outage, App Store renewals in {country} took up to five days to reach us "
     "instead of three. Apple redelivered everything and nothing was lost. Only {country} was affected."),
    ("Meta spend loaded twice for one day", ["acquisition", "data_platform"], "raw.ad_spend_daily",
     "The ad-spend connector ran twice for {country} and loaded Meta spend for one day twice. We deleted the second "
     "copy within the hour. Spend in the warehouse matches Meta's billing."),
    ("identity_map missed some Android links", ["engagement", "users", "data_platform"], "raw.identity_map",
     "A login-service deploy skipped writing identity links for Android users who signed in for the first time "
     "over about {h} hours. We backfilled the links from the auth logs two days later, so identity_map is complete again."),
    ("Marts a day stale after a failed dbt run", ["data_platform"], "marts",
     "The overnight dbt run failed on a schema test, so every mart showed the day before until we fixed the test and "
     "reran at 10:40. Raw tables were current the whole time."),
    ("GBP invoices used yesterday's exchange rate", ["revenue", "data_platform"], "raw.stripe_invoices",
     "For one day, invoices in pounds were converted to dollars at the previous day's rate. The difference was a "
     "few dollars in total, and the amounts were recomputed the same week."),
    ("Signup form errors on Safari", ["acquisition", "product_releases"], "raw.app_users",
     "A front-end release broke the signup button on Safari for about {h} hours. Some visitors couldn't sign up until "
     "the rollback. Accounts that were created are complete in the warehouse."),
    ("Push notifications paused", ["engagement", "product_releases"], "none",
     "An expired push certificate stopped iOS notifications for {h} hours. Shift reminders went by email instead. "
     "No data was affected."),
]


def incident(i: int, rng: random.Random) -> Doc:
    title, topics, table, text = INCIDENTS[i % len(INCIDENTS)]
    day = C.START + timedelta(days=rng.randint(5, (C.END - C.START).days - 10))
    d = day + timedelta(days=rng.randint(2, 9))
    country = COUNTRY_NAMES[rng.choice(["AU", "DE", "GB", "SE", "NL", "FR"])]
    body = "\n".join([
        f"# Incident review: {title}", "",
        f"**When:** {dm(day)}. **Status:** resolved. **Severity:** {rng.choice(['low', 'low', 'medium'])}.", "",
        "**What happened.** " + text.format(h=rng.randint(2, 9), country=country), "",
        f"**Tables:** {table}. **Owner:** {rng.choice(ROLES['data'] + ROLES['engineering']).removeprefix('role.').replace('_', ' ')}.", "",
        "**Follow-ups.** " + rng.choice([
            "Add an alert on the loader's row count.", "Document the retry behaviour in the runbook.",
            "Add a reconciliation check to the nightly tests.", "Move the job to the new scheduler."])])
    return Doc(id=f"doc.incident_{i:03d}", path=f"engineering/incidents/{d}-incident-{i:03d}.md",
               title=f"Incident review: {title}", date=d, author="role.data_lead", kind="incident", topics=topics,
               body=body, tags=["resolved_incident"])


# --- meetings ---------------------------------------------------------------------------------------------------------

AGENDA = {
    "growth": ["channel mix for next month", "creative refresh for paid social", "referral programme rewards",
               "landing page tests", "SEO content calendar", "trial-to-paid follow-ups", "budget pacing by country"],
    "finance": ["month-end close timing", "VAT filing for the EU", "store fee reconciliation", "board pack numbers",
                "pricing review for Team", "refund requests", "forecast for Q1"],
    "product": ["roadmap for {feature}", "feedback on {feature}", "bugs in {feature}", "design review of {feature}",
                "beta of {feature}", "metrics for {feature}"],
    "data": ["dbt test failures", "new marts for {feature}", "dashboard clean-up", "access requests",
             "documentation backlog", "warehouse costs", "event naming conventions"],
    "engineering": ["release train", "on-call handover", "incident follow-ups", "mobile release for {feature}",
                    "database upgrade", "API rate limits", "flaky tests"],
    "support": ["ticket backlog", "macros for {feature}", "top contact reasons", "help centre articles",
                "escalations to engineering", "weekend cover"],
}


def meeting(team: str, ws: date, rng: random.Random) -> Doc:
    d = ws + timedelta(days=rng.randint(0, 3))
    items = [a.format(feature=rng.choice(FEATURES)) for a in _pick(rng, AGENDA[team], 3)]
    extra = []
    if team == "growth" and ws <= C.CA_PAID_SEARCH_PAUSE < ws + timedelta(days=7):
        extra.append("Canada's paid-search budget for Q4 is spent. Search stops today and restarts in January.")
    if team == "product" and ws <= C.ONBOARDING_V2 + timedelta(days=7) < ws + timedelta(days=7):
        extra.append("Canada trial conversion looks soft since the checklist v2 pilot started. Worth checking before "
                     "the global rollout? Agreed to keep going: the checklist only changes the first session.")
    if team == "data" and ws <= C.TRACKER_MIGRATION < ws + timedelta(days=7):
        extra.append("Tracker migration went out on Monday. The web app now also loads the app SDK.")
    if team == "finance" and ws <= C.BF_PROMO[0] < ws + timedelta(days=7):
        extra.append("Black Friday: discounts reduce net revenue, but MRR stays at list price.")
    notes = [f"- **{it[0].upper() + it[1:]}.** " + rng.choice([
        "Discussed, no change for now.", "Owner to write up options by Friday.", "Agreed to try it for two weeks.",
        "Parked until after the release.", "Needs input from another team.", "Done, closing this item."]) for it in items]
    notes += [f"- {e}" for e in extra]
    body = "\n".join([f"# {team.title()} sync, {dm(d)}", "", f"**Attendees:** {_people(rng, team)}.", "", *notes, "",
                      "**Actions:** " + rng.choice(["owners above", "none new", "see the tracker", "follow up in the channel"]) + "."])
    return Doc(id=f"doc.meeting_{team}_{d:%Y_%m_%d}", path=f"meetings/{team}/{d}-{team}-sync.md",
               title=f"{team.title()} sync, {dm(d)}", date=d, author=ROLES[team][0], kind="meeting",
               topics={"growth": ["acquisition"], "finance": ["revenue"], "product": ["product_releases"],
                       "data": ["data_platform"], "engineering": ["engineering"], "support": ["customer_feedback"]}[team],
               body=body, tags=["misattribution"] if extra and team == "product" else [])


# --- data-channel threads ---------------------------------------------------------------------------------------------

THREADS = [
    # (question, answer before the change, answer after, change date or None, topics)
    ("Does MRR include the Black Friday discount?",
     None, "No. MRR is list price for every paying subscription. Discounts show up in net revenue.", None, ["revenue"]),
    ("Do trials with a card count as paying?",
     "Yes, on the growth dashboard: paying users are paid subscriptions plus trials with a card on file.",
     "No. Since 15 Sep there's one definition, finance's: only subscriptions in a paid period. Trials never count.",
     PAYING_AGREED, ["subscriptions"]),
    ("How do I count weekly actives?",
     "Distinct user_id in events_web plus distinct device_id in events_mobile.",
     "Count people through identity_map, or use the weekly actives mart. Adding the two trackers counts most web "
     "users twice since the September migration.", WAU_FIXED, ["engagement"]),
    ("Why is Google Play revenue low for last week?",
     None, "Play Console reports arrive up to seven days late. Last week's figure will fill in.", None, ["revenue"]),
    ("Is NPS in the warehouse?",
     None, "No. NPS lives in Typeform exports in a Google Sheet. Nothing in the warehouse.", None, ["customer_feedback"]),
    ("Are support tickets in the warehouse?",
     None, "No, they're in Zendesk. Customer success has the Zendesk Explore dashboards.", None, ["customer_feedback"]),
    ("How do mobile cancellations show up?",
     "They don't, really. App subscribers barely cancel.",
     "The store exports have no cancellation date. A store subscription has ended when its last paid period expires "
     "with no renewal.", date(2026, 9, 2), ["retention"]),
    ("Which revenue number goes in the board pack?",
     None, "Net revenue from the finance handbook: collected, after discounts, before VAT, all three rails.", None, ["revenue"]),
    ("Can I sum amount_paid_usd after joining invoice lines?",
     None, "No, that counts each invoice once per line and keeps VAT. Use the payments mart.", None, ["revenue"]),
    ("Which conversion rate do we report?",
     None, "Trial to paid, on complete cohorts. Signup to trial is a different step and we don't report it weekly.",
     None, ["trials"]),
]


def thread(i: int, rng: random.Random) -> Doc:
    q, before, after, when, topics = THREADS[i % len(THREADS)]
    if when and before:
        d = (when - timedelta(days=rng.randint(5, 80))) if rng.random() < 0.5 else (when + timedelta(days=rng.randint(1, 60)))
    else:
        d = C.START + timedelta(days=rng.randint(10, (C.END - C.START).days))
    d = max(C.START, min(d, C.END))
    answer = before if when and before and d < when else after
    asker = rng.choice(ROLES["product"] + ROLES["support"] + ROLES["marketing"] + ROLES["sales"])
    who = rng.choice(ROLES["data"] + ROLES["finance"] + ROLES["growth"])
    body = "\n".join([f"# #data-questions: {q}", "", f"**{asker.removeprefix('role.').replace('_', ' ')}** ({dm(d)}): {q}", "",
                      f"**{who.removeprefix('role.').replace('_', ' ')}:** {answer}", "",
                      f"**{asker.removeprefix('role.').replace('_', ' ')}:** " + rng.choice(["Thanks!", "Got it.", "Perfect, thank you.", "Makes sense."])])
    return Doc(id=f"doc.thread_{i:04d}", path=f"slack/data-questions/{d}-{i:04d}.md", title=f"#data-questions: {q}",
               date=d, author=who, kind="thread", topics=topics, body=body,
               tags=["stale_answer"] if when and before and d < when else [])


# --- systems outside the warehouse ------------------------------------------------------------------------------------

OUTSIDE = [
    ("Support tickets (Zendesk)", "customer_feedback", "Zendesk", "Tickets, macros, satisfaction ratings and response "
     "times. Customer success reports from Zendesk Explore. There's no export to the warehouse yet; it's on the data "
     "team's list for next year."),
    ("NPS and surveys (Typeform)", "customer_feedback", "Typeform", "The quarterly NPS survey and ad hoc surveys. "
     "Responses export to a Google Sheet owned by customer success. Not in the warehouse."),
    ("Sales pipeline (HubSpot)", "sales", "HubSpot", "Leads, demos and deals for the Team plan. The sales team "
     "reports from HubSpot dashboards. Not in the warehouse."),
    ("Payroll and headcount (Gusto)", "people_ops", "Gusto", "Payroll, headcount and benefits. People team only. Not "
     "in the warehouse, and never will be."),
    ("General ledger (QuickBooks)", "revenue", "QuickBooks", "Journals, store payouts net of fees, and expenses. "
     "Finance reconciles it to the warehouse's net revenue every month. Not in the warehouse."),
    ("Product analytics funnels (old tool)", "engagement", "a retired product analytics tool", "Funnels from before the "
     "September tracker migration. The tool was switched off in October, and its data wasn't migrated."),
    ("Feature flags (LaunchDarkly)", "product_releases", "LaunchDarkly", "Which users saw which feature, and when. "
     "Experiment assignments live here, not in the warehouse."),
    ("App store reviews", "customer_feedback", "App Store Connect and Play Console", "Ratings and review text. "
     "Product reads them weekly. Not in the warehouse."),
    ("Help centre traffic", "customer_feedback", "Zendesk Guide", "Article views and searches. Not in the warehouse."),
    ("Email campaigns (Customer.io)", "acquisition", "Customer.io", "Lifecycle and trial emails, opens and clicks. "
     "Not in the warehouse."),
]


def outside(i: int, rng: random.Random) -> Doc:
    title, topic, system, text = OUTSIDE[i % len(OUTSIDE)]
    d = C.START + timedelta(days=rng.randint(0, (C.END - C.START).days))
    body = "\n".join([f"# Data source: {title}", "", f"**System:** {system}.", "", text, "",
                      f"**Ask:** {rng.choice(['customer success', 'the data lead', 'finance', 'product', 'sales'])} for access."])
    return Doc(id=f"doc.source_outside_{i:03d}", path=f"data/sources-outside/{i:03d}-{title.split(' (')[0].lower().replace(' ', '-')}.md",
               title=f"Data source: {title}", date=d, author="role.data_lead", kind="outside_source", topics=[topic],
               body=body, tags=["not_in_warehouse"])


# --- ordinary company paperwork ---------------------------------------------------------------------------------------

def _para(rng, sents, k):
    return " ".join(_pick(rng, sents, k))


NOISE = {
    "people_ops": [
        ("Hiring: {role}", lambda r: [
            f"We're hiring a {r['role']} to join the {r['team']} team, remote within two hours of {r['city']}'s time zone.",
            _para(r["rng"], ["You'll work closely with the leads on the roadmap.", "Most of the work is async, with two "
                  "meetings a week.", "We pay the same band in every country, adjusted for currency.", "You'll own a "
                  "real area from your first month.", "We use written proposals for anything bigger than a week of work.",
                  "The interview loop is four conversations and a short paid exercise."], 4),
            "Apply through the careers page. Referrals go to the people team."]),
        ("Interview loop: {role}", lambda r: [
            f"Loop for the {r['role']} role. Hiring manager: {r['owner']}.",
            "1. Intro call (30 minutes). 2. Work sample, paid, about three hours. 3. Deep dive with the team. "
            "4. Values conversation.",
            _para(r["rng"], ["Write feedback within a day.", "Don't discuss the candidate before everyone has written "
                  "feedback.", "Use the scorecard in the hiring tool.", "Decline kindly and quickly."], 3)]),
        ("Leave policy update", lambda r: [
            _para(r["rng"], ["From next month, everyone gets the public holidays of their own country.", "Unused leave "
                  "carries over up to five days.", "Parental leave is sixteen weeks at full pay.", "Sick leave doesn't "
                  "need a note for the first three days.", "Please book leave in the HR tool so cover can be planned."], 4)]),
        ("Benefits enrolment", lambda r: [
            "Open enrolment runs for two weeks.",
            _para(r["rng"], ["The learning budget renews in January.", "Home office stipends are now paid quarterly.",
                  "Health cover changes take effect on the first of the month.", "Questions go to the people team channel."], 3)]),
        ("Onboarding checklist for new hires", lambda r: [
            "Day one: laptop, accounts, buddy lunch. Week one: shadow support for a morning, read the handbook, "
            "meet each lead. Month one: ship something small.",
            "Your buddy is your first stop for questions that feel too small to ask anywhere else."]),
    ],
    "it_security": [
        ("Security training reminder", lambda r: [
            "Annual security training is due by the end of the month. It takes about 40 minutes.",
            _para(r["rng"], ["Report phishing with the button in your mail client.", "Never share 2FA codes.",
                  "Lock your screen when you step away.", "Use the password manager for every work account.",
                  "Customer data stays in approved tools only."], 3)]),
        ("Laptop refresh", lambda r: [
            f"Laptops older than three years get replaced this quarter. {r['vendor']} access moves with your account.",
            "Back up anything local before the swap. IT wipes old machines before they're recycled."]),
        ("Access review", lambda r: [
            f"Quarterly access review for {r['vendor']}. Owners, please confirm who still needs access by Friday.",
            "Anyone not confirmed loses access the following Monday. They can request it again in the IT channel."]),
        ("New tool approved: {vendor}", lambda r: [
            f"{r['vendor']} is approved for company use. Sign in with your work account.",
            _para(r["rng"], ["Don't upload customer data without a data processing agreement.", "The free tier is fine "
                  "for personal use at work.", "Ask IT before connecting it to other tools."], 2)]),
    ],
    "workplace": [
        ("Team offsite in {city}", lambda r: [
            f"This year's offsite is in {r['city']}, three days in spring. Travel is booked by the office manager.",
            _para(r["rng"], ["Day one is strategy, day two is team time, day three is for fun.", "Let us know about "
                  "dietary needs by the end of the month.", "Partners are welcome at the dinner.", "We'll cover travel "
                  "and two nights."], 3)]),
        ("Holiday schedule", lambda r: [
            "The office is closed between the holidays. Support runs a reduced rota with two people a day.",
            "Please set your status and an out-of-office message."]),
        ("Coworking stipend", lambda r: [
            f"If you live near {r['city']}, you can use the coworking stipend for a hot desk.",
            "Submit receipts monthly through the expenses tool."]),
    ],
    "engineering": [
        ("Release notes: {feature}", lambda r: [
            f"This release improves {r['feature']}.",
            _para(r["rng"], ["Managers can now undo the last change.", "Loading is faster on large teams.",
                  "Fixed a crash on older Android phones.", "Dark mode now covers every screen.", "Notifications are "
                  "grouped by shift.", "Accessibility labels were added throughout."], 3)]),
        ("RFC: {feature} service split", lambda r: [
            f"Proposal to move {r['feature']} into its own service.",
            _para(r["rng"], ["The main risk is the migration window.", "We'd keep the API stable.", "Cost should be "
                  "about the same.", "We'll need a feature flag for the rollout.", "On-call moves to the owning team."], 3),
            "Comments by the end of next week."]),
        ("Retro: mobile release", lambda r: [
            "What went well: the beta caught two bugs. What didn't: the release notes were late.",
            "Next time: freeze strings a week earlier."]),
        ("On-call handbook", lambda r: [
            "Primary and secondary rotate weekly. Page the secondary if you haven't acknowledged in ten minutes.",
            "Write an incident review for anything that affects customers for more than 30 minutes."]),
    ],
    "design": [
        ("Design review: {feature}", lambda r: [
            f"Reviewed the new flows for {r['feature']}.",
            _para(r["rng"], ["The empty state needs a clearer first action.", "Colour contrast fails on the secondary "
                  "buttons.", "Managers want fewer taps for common edits.", "The tablet layout needs its own pass.",
                  "Copy should say 'shift' consistently, not 'slot'."], 3)]),
    ],
    "customer_research": [
        ("Customer interview: {customer}", lambda r: [
            f"Talked to the scheduling lead at {r['customer']}.",
            _para(r["rng"], ["They build the rota on Sunday evenings.", "Swaps used to happen in a group chat.",
                  "They'd pay more for labour cost forecasts.", "Their staff mostly use the Android app.", "They tried "
                  "two other tools before us.", "Clock-in is the feature they'd miss most.", "They want rotas to "
                  "respect contract hours."], 4),
            "Tagged in the research repository."]),
    ],
    "company": [
        ("All-hands notes", lambda r: [
            _para(r["rng"], [f"Product demoed {r['feature']}.", "We welcomed two new teammates.", "The roadmap for next "
                  "quarter is in the planning doc.", "Questions from the anonymous form were answered at the end.",
                  "Support shared the top three customer requests.", "Engineering showed the new release process."], 4)]),
        ("Company newsletter", lambda r: [
            _para(r["rng"], [f"Shout-out to support for a busy week with {r['feature']}.", f"Read the customer story "
                  f"about {r['customer']}.", "The book club is reading a new title.", "Lunch-and-learn on Thursday.",
                  "Remember to book leave for the holidays.", "New hires introduced themselves in the intro channel."], 4)]),
        ("Planning: next quarter", lambda r: [
            f"Themes: reliability, {r['feature']}, and making the first week of a trial easier.",
            "Each team writes a one-page plan. Leads review them together in two weeks."]),
    ],
}


DETAIL = {
    "people_ops": ["Managers should check the guide before their first conversation about it.",
                   "If something here doesn't fit your situation, talk to the people team rather than working around it.",
                   "We'll revisit this after six months and share what changed.", "The handbook page has the full wording.",
                   "Contractors follow the terms in their own agreements.", "Your manager approves, and the people team records it.",
                   "Local law wins where it gives you more.", "We publish anonymised numbers on this once a year.",
                   "Questions about pay go to the people lead directly.", "Please don't share offer details in public channels."],
    "it_security": ["Requests go through the IT channel, not direct messages.", "Shared accounts aren't allowed for any tool.",
                    "Lost or stolen devices must be reported the same day.", "Two-factor authentication is required everywhere it's offered.",
                    "Browser extensions need approval if they can read page content.", "We review vendor access every quarter.",
                    "Keep the operating system updated within a week of a release.", "Personal devices can't hold customer data."],
    "workplace": ["Receipts go in the expenses tool within 30 days.", "The office manager books group travel.",
                  "Quiet hours are respected across time zones.", "Bring your laptop charger; the venue has few spares.",
                  "Accessibility needs are planned for first, not last.", "Let us know a week ahead if plans change.",
                  "Childcare costs during company travel can be expensed.", "We pick venues that are reachable by train."],
    "engineering": ["Rollouts start at 5% and widen daily if error rates hold.", "Every change needs a reviewer outside the author's pod.",
                    "Database migrations run in a separate deploy.", "Feature flags are removed within two sprints of a full rollout.",
                    "Alerts page only for customer-facing problems.", "Load tests run against the staging copy, never production.",
                    "Runbooks live next to the service code.", "Mobile releases go out on Tuesdays and Thursdays."],
    "design": ["Prototypes are tested with at least five customers before build.", "Copy follows the style guide: plain words, short sentences.",
               "Every flow gets an empty, loading and error state.", "Designs are shared early, in rough form.",
               "We check every screen at the largest text size.", "Icons come from the shared library only."],
    "customer_research": ["Notes are summarised within a day and tagged by theme.", "We don't promise features in interviews.",
                          "Recordings are kept for 90 days with consent.", "Each interview is about 45 minutes.",
                          "Themes are reviewed monthly with product and design.", "Customers get a gift card as thanks."],
    "company": ["Recordings are in the shared drive for anyone who missed it.", "Questions can be asked anonymously in the form.",
                "Next month's session is hosted by the support team.", "Slides are linked in the channel.",
                "We'll share the plan in writing before the next all-hands.", "Thanks to everyone who helped prepare."],
}


def noise(i: int, rng: random.Random) -> Doc:
    area = rng.choice(list(NOISE))
    title_t, fn = rng.choice(NOISE[area])
    team = rng.choice(list(ROLES))
    r = {"rng": rng, "role": rng.choice(["product designer", "backend engineer", "support specialist", "data analyst",
                                         "mobile engineer", "account executive", "content marketer"]),
         "team": team, "city": rng.choice(CITIES), "owner": rng.choice(ROLES[team]).removeprefix("role.").replace("_", " "),
         "vendor": rng.choice(VENDORS), "feature": rng.choice(FEATURES), "customer": rng.choice(CUSTOMERS)}
    title = title_t.format(**{k: v for k, v in r.items() if k != "rng"})
    d = C.START + timedelta(days=rng.randint(0, (C.END - C.START).days))
    sections = [*fn(r)]
    for heading in _pick(rng, ["Details", "Why", "What changes", "Who this affects", "Timeline", "FAQ", "Next steps"],
                         rng.randint(1, 3)):
        sections.append(f"**{heading}.** " + _para(rng, DETAIL[area], rng.randint(3, 5)))
    sections.append(f"Owner: {r['owner']}. Last reviewed {dm(d)}. Questions in the #{area.replace('_', '-')} channel.")
    body = "\n\n".join([f"# {title}", *sections])
    author = {"people_ops": "role.people_lead", "it_security": "role.it_admin", "workplace": "role.office_manager",
              "engineering": "role.engineering_lead", "design": "role.product_designer",
              "customer_research": "role.product_lead", "company": "role.ceo"}[area]
    return Doc(id=f"doc.note_{i:05d}", path=f"{area}/{d}-{i:05d}.md", title=title, date=d, author=author, kind="noise",
               topics=[area], body=body, tags=["noise"])


# --- the two buried issues, and their look-alikes -------------------------------------------------------------------
# Each issue is written down in exactly one document (cw/corpus/world.py makes the data match). The look-alikes are
# the same kind of note about another platform, an earlier release, or an answer from before the rule changed.

def sdk_notes() -> list[Doc]:
    def note(doc_id, path, title, d, author, paras, tags):
        body = "\n\n".join([f"# {title}", *paras])
        return Doc(id=doc_id, path=path, title=title, date=d, author=author, kind="engineering_note",
                   topics=["engineering", "data_platform"], body=body, tags=tags)
    return [
        note("doc.release_ios_analytics_sdk_4_0_1", "engineering/mobile/2026-09-14-ios-analytics-sdk-4-0-1.md",
             "iOS app: analytics SDK 4.0.1", C.TRACKER_MIGRATION, "role.mobile_engineer",
             ["Replaces ios-sdk 3.1.4 with the shared analytics SDK, the same one the web app now loads.",
              "**Changes.** One SDK on every platform. Events keep their names. Uploads retry with backoff when the "
              "phone is offline.",
              "**Known issues.** None."], ["lookalike"]),
        note("doc.release_android_analytics_sdk_4_0_1", "engineering/mobile/2026-09-14-android-analytics-sdk-4-0-1.md",
             "Android app: analytics SDK 4.0.1", C.TRACKER_MIGRATION, "role.mobile_engineer",
             ["Replaces android-sdk 3.1.2 with the shared analytics SDK.",
              "**Fixed before release.** The beta build sent event times in milliseconds instead of seconds. The "
              "release build sends seconds, like every other SDK, and no beta events reached the warehouse.",
              "**Known issues.** None."], ["lookalike", "resolved_incident"]),
        note("doc.release_ios_analytics_sdk_4_1_0", "engineering/mobile/2026-11-04-ios-analytics-sdk-4-1-0.md",
             "iOS app: analytics SDK 4.1.0", date(2026, 11, 4), "role.mobile_engineer",
             ["Rolled out through the App Store from 2 Nov. Most phones update within a week or two.",
              "**Changes.** Uploads are batched to save battery. Crash reports include the screen name.",
              "**Known issue.** 4.1.0 sends `event_time` in milliseconds since 1970, and the loader still reads it as "
              "seconds. Events from 4.1.0 land in `raw.events_mobile` with times tens of thousands of years in the "
              "future, and the marts built from them (`fct_activity_daily`, `fct_activity_weekly`) carry the same "
              "far-future dates. Anything counted from iOS app events since 2 Nov misses those events.",
              "**Workaround until the loader fix.** Divide by a thousand. In raw: "
              "`make_timestamp(epoch_us(event_time) // 1000)` where `sdk_version = 'analytics-sdk 4.1.0'`. In the "
              "marts, fix the day in `fct_activity_daily` with "
              "`cast(make_timestamp(epoch_us(cast(activity_date as timestamp)) // 1000) as date)` for dates after "
              "the year 2100, then count weekly actives from the fixed days. `fct_activity_weekly` can't be fixed in "
              "place.",
              "**Fix.** The loader change ships with 4.1.1 in January."], ["buried_issue", "issue_sdk_ms"]),
    ]


def refund_threads() -> list[Doc]:
    def thread_doc(doc_id, path, title, d, lines, topics, tags):
        body = "\n\n".join([f"# {title}", *[f"**{who}** ({dm(d)}): {text}" if i == 0 else f"**{who}:** {text}"
                                             for i, (who, text) in enumerate(lines)]])
        return Doc(id=doc_id, path=path, title=title, date=d, author="role.finance_lead", kind="thread",
                   topics=topics, body=body, tags=tags)
    return [
        thread_doc("doc.thread_refunds_july", "slack/data-questions/2026-07-15-refunds.md",
                   "#data-questions: Do refunds come out of net revenue?", date(2026, 7, 15),
                   [("customer success lead", "If we refund someone, does that come out of net revenue?"),
                    ("finance lead", "Not in the warehouse. We hardly ever refund, and finance handles the odd one "
                                     "by hand in QuickBooks."),
                    ("customer success lead", "Thanks!")], ["revenue"], ["stale_answer"]),
        thread_doc("doc.thread_finance_refunds_november", "slack/finance/2026-11-02-refunds.md",
                   "#finance: refunds under the 14-day promise", date(2026, 11, 2),
                   [("finance analyst", "Support started the 14-day refund promise on web yesterday: any web payment "
                                        "can be refunded within 14 days, no questions asked. How do refunds show up in "
                                        "net revenue?"),
                    ("finance lead", "From 1 Nov, net revenue is after refunds. Subtract refunds in the month they're "
                                     "issued. They're in `fct_refunds` (raw: `stripe_refunds`). `fct_payments` doesn't "
                                     "read them yet, so subtract them yourself, and use `net_usd` so VAT stays out."),
                    ("finance analyst", "So from November it's net revenue from fct_payments minus fct_refunds by "
                                        "refund date? And October and earlier stay as they were?"),
                    ("finance lead", "Yes to both. App Store and Google Play refunds are rare and Apple and Google "
                                     "handle them, so leave those out.")],
                   ["revenue"], ["buried_issue", "issue_refunds"]),
    ]

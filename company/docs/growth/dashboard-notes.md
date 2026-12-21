---
id: doc.growth_dashboard_notes
title: Growth dashboard notes
date: '2026-06-10'
author: role.growth_analyst
status: superseded
superseded_by: doc.decision_paying_subscribers
topics:
- subscriptions
- engagement
entities:
- metric.paying_users
- metric.weekly_active_users
defines:
- family: paying_subscribers
  owner: role.growth_lead
access:
- all_staff
---

# Growth dashboard notes

How the growth dashboard computes its headline tiles.

- **Paying users:** paid subscriptions plus trials with a card on file, because those trials convert automatically
  unless someone cancels.
- **Weekly actives:** distinct ids across the web tracker (`events_web.user_id`) and the app tracker
  (`events_mobile.device_id`) in the week.
- **Trial conversion:** trials started in a week that reached a paid charge, from `app_trials` and the billing rails.

*Superseded 15 Sep 2026: "paying users" is retired; see the paying subscriber decision.*

---
id: doc.tracker_migration
title: Moving the web app to the app SDK
date: '2026-09-10'
author: role.data_lead
status: current
topics:
- engagement
- data_platform
entities:
- metric.weekly_active_users
access:
- all_staff
---

# Moving the web app to the app SDK

From **14 Sep 2026** every client moves to analytics SDK 4.0. The iOS and Android apps pick it up
as people update the app, over about four weeks. The web app loads it too, and the old web tracker keeps running in
parallel until it is retired (planned for Q1 2027). So for now most web sessions are recorded twice:

- once in `events_web`, keyed by `anonymous_id` and `user_id`
- once in `events_mobile` with `platform = 'web'`, keyed by the SDK's own `device_id`

The SDK doesn't record every web session (about 94% in testing), and it timestamps events when it sends a batch, a few
seconds after the web tracker. The web app never logs the SDK in, so its device ids are not in `identity_map`.

For web activity use `events_web` only, and take `platform = 'web'` rows out of `events_mobile`. Count people through
`identity_map`, never by unioning raw ids from the two tables.

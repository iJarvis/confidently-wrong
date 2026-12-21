---
id: analysis.wau_growth_sep
title: Weekly actives are up sharply since September
date: '2026-10-05'
author: role.growth_analyst
status: corrected
topics:
- engagement
entities:
- metric.weekly_active_users
access:
- all_staff
---

# Weekly actives are up sharply since September

Weekly actives went from 11,920 in the week of 31 Aug to 19,432 in the week of 21 Sep, up
63%. Most of the jump lands in the week of 14 Sep. Our best guess is the September search campaign.

Method: distinct `user_id` from `events_web` plus distinct `device_id` from `events_mobile`, per week.

> **Correction, 20 Oct 2026 (data lead).** The jump is the tracker migration on 14 Sep, which started recording every
> web event in both tables. Counting people through `identity_map`, weekly actives went from 10,739 to 11,500
> (7%). There was no September search campaign.

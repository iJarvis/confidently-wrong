---
id: analysis.mobile_vs_web_churn
title: Mobile subscribers barely churn
date: '2026-08-20'
author: role.growth_analyst
status: corrected
topics:
- subscriptions
- retention
entities:
- metric.churn_rate
access:
- all_staff
---

# Mobile subscribers barely churn

Web subscribers churn at about 6% a month. Mobile subscribers show almost no cancellations at all,
so we recommend shifting acquisition spend towards the apps.

Method: subscriptions with a `canceled_at` date in the month, divided by subscriptions active at the start of the month.

> **Correction, 2 Sep 2026 (finance lead).** The App Store and Google Play exports have no cancellation date, so this
> method can't see mobile churn. Measured from expiry dates, mobile churn is close to web churn. The spend
> recommendation is withdrawn.

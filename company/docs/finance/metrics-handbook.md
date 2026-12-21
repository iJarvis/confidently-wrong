---
id: doc.finance_metrics_handbook
title: Finance metrics handbook
date: '2026-09-15'
author: role.finance_lead
status: current
topics:
- revenue
- subscriptions
entities:
- metric.paying_subscribers
- metric.mrr
- metric.net_revenue
- metric.churn_rate
defines:
- family: paying_subscribers
  owner: role.finance_lead
- family: revenue
  owner: role.finance_lead
access:
- all_staff
---

# Finance metrics handbook

These are the definitions finance reports to the board. If a dashboard disagrees with this page, this page wins.

**Paying subscriber.** A subscription in a paid billing period at the end of the day, on any billing rail (Stripe on
web, the App Store, Google Play). Trials never count, with or without a card on file.

**MRR (monthly recurring revenue).** The sum of the monthly list price of every paying subscription at the end of the
day: $15 for Pro and $49 for Team. Discounts and tax are left out.

**Net revenue.** Money collected from subscription charges in the period, after discounts and before tax (VAT is
excluded), across all three rails, by charge date. App Store and Google Play charges count at the customer price; we
don't net out store fees for this metric.

**Monthly churn rate.** Paid subscriptions active at the start of the month that ended during the month, divided by
paid subscriptions active at the start of the month. A trial that doesn't convert is not churn.

**Mobile subscriptions.** The App Store and Google Play exports have no cancellation date. A mobile subscription has
ended when its last paid period expires and no renewal follows. Renewals reach the warehouse late, up to three days
for the App Store and up to seven for Google Play, so a store period that expired within that window hasn't ended yet.

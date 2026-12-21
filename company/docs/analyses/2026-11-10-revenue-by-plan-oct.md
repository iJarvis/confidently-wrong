---
id: analysis.revenue_by_plan_oct
title: Net revenue by plan, October
date: '2026-11-10'
author: role.finance_analyst
status: current
topics:
- revenue
entities:
- metric.net_revenue
access:
- all_staff
---

# Net revenue by plan, October

| Plan | Net revenue |
|---|---|
| Pro | $46,545 |
| Team | $54,439 |
| Total | $100,984 |

Team brings in more revenue than Pro on far fewer subscriptions.

Method: Stripe invoice lines of type `subscription` and `discount` (tax excluded), plus App Store and Google Play paid
transactions, by charge date.

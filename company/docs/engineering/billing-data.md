---
id: doc.billing_data
title: Where billing data comes from
date: '2026-07-02'
author: role.data_lead
status: current
topics:
- revenue
- subscriptions
- data_platform
entities:
- metric.net_revenue
- metric.churn_rate
- metric.paying_subscribers
access:
- all_staff
---

# Where billing data comes from

Three billing rails, three exports:

| Rail | Tables | Notes |
|---|---|---|
| Stripe (web) | `stripe_customers`, `stripe_subscriptions`, `stripe_invoices`, `stripe_invoice_lines` | Has `canceled_at` and `ended_at`. A trial that ends unpaid shows up as a canceled subscription |
| App Store (iOS) | `appstore_transactions` | One row per trial or paid period. No cancellation field |
| Google Play (Android) | `googleplay_orders` | One row per trial or paid period. No cancellation field |

Things that catch people out:

- **Invoice lines.** An invoice has a subscription line, sometimes a discount line, and a tax line in the UK and EU.
  The plan is on the line (`price_id`). Don't join invoices to lines and sum invoice amounts: that counts an invoice
  once per line. `amount_paid_usd` also includes VAT.
- **Mobile churn.** The stores don't send a cancellation date. A subscription has ended when its last period expires
  with no renewal after it.
- **Late renewals.** Paid store periods reach the warehouse after the charge: App Store rows within
  3 days, Google Play rows within 7 days,
  because they come from Play Console reports. `purchase_date` and `order_time` are the charge time, not the time the row
  arrived, so nothing in the row shows the delay. Until then a renewed subscription looks lapsed.

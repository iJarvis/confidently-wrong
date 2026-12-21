-- One row per paid billing period, across the three rails. Tax is kept separate; net is after discounts, before tax.
with stripe_lines as (
    select
        invoice_id,
        max(case when line_type = 'subscription' then regexp_extract(price_id, 'price_(\w+)_monthly', 1) end) as plan,
        sum(case when line_type = 'subscription' then amount_usd else 0 end) as gross_usd,
        -sum(case when line_type = 'discount' then amount_usd else 0 end) as discount_usd,
        sum(case when line_type = 'tax' then amount_usd else 0 end) as tax_usd
    from {{ source('raw', 'stripe_invoice_lines') }}
    group by invoice_id
)
select
    i.invoice_id as payment_id, 'stripe' as rail, i.subscription_id, c.user_id, l.plan,
    i.created_at as charged_at, i.period_start, i.period_end,
    l.gross_usd, l.discount_usd, l.tax_usd, l.gross_usd - l.discount_usd as net_usd
from {{ source('raw', 'stripe_invoices') }} i
join stripe_lines l using (invoice_id)
join {{ source('raw', 'stripe_customers') }} c using (customer_id)
where i.status = 'paid'
union all
select
    transaction_id, 'app_store', original_transaction_id, user_id,
    regexp_extract(product_id, 'com\.shiftnook\.(\w+)\.monthly', 1),
    purchase_date, purchase_date, expires_date, price_usd, 0, 0, price_usd
from {{ source('raw', 'appstore_transactions') }}
where not is_trial_period
union all
select
    order_id, 'google_play', purchase_token, user_id, regexp_extract(sku, '(\w+)_monthly', 1),
    order_time, order_time, expiry_time, price_usd, 0, 0, price_usd
from {{ source('raw', 'googleplay_orders') }}
where not is_free_trial

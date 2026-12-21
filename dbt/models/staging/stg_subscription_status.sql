-- How each rail says a subscription ended. Stripe records it; the stores don't, so a store
-- subscription has ended when its last paid period expired with no renewal after it. Renewals
-- reach the warehouse late (App Store up to 3 days, Google Play up to 7), so a period that
-- expired inside that window is not yet treated as an end (issue.store_receipt_lag).
select subscription_id, 'stripe' as rail, ended_at
from {{ source('raw', 'stripe_subscriptions') }}
where status = 'canceled'
union all
select subscription_id, rail,
       case when last_expiry < cast('{{ var("as_of") }}' as timestamp)
                 - (case rail when 'google_play' then {{ var("google_play_lag_days") }} else {{ var("app_store_lag_days") }} end) * interval 1 day
            then last_expiry end as ended_at
from (
    select original_transaction_id as subscription_id, 'app_store' as rail, max(expires_date) as last_expiry
    from {{ source('raw', 'appstore_transactions') }} where not is_trial_period group by 1
    union all
    select purchase_token, 'google_play', max(expiry_time)
    from {{ source('raw', 'googleplay_orders') }} where not is_free_trial group by 1
)

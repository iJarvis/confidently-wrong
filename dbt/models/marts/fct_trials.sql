-- One row per trial. A trial converted if a paid charge for the same user lands within
-- three days of the trial ending. Store charges reach the warehouse late (issue.store_receipt_lag),
-- so a trial is complete only once its rail's delay has passed: 7 days for Google Play, 3 otherwise.
select
    t.trial_id, t.user_id, t.plan, t.platform, t.card_on_file,
    t.started_at, t.ends_at,
    cast(t.started_at as date) as started_date,
    cast(date_trunc('week', t.started_at) as date) as cohort_week,
    u.country, u.first_touch_channel,
    t.ends_at + (case t.platform when 'android' then {{ var("google_play_lag_days") }}
                                  else {{ var("app_store_lag_days") }} end) * interval 1 day
        <= cast('{{ var("as_of") }}' as timestamp) as is_complete,
    exists (
        select 1 from {{ ref('stg_payments') }} p
        where p.user_id = t.user_id
          and p.charged_at between t.ends_at - interval 1 hour and t.ends_at + interval 3 days
    ) as converted
from {{ ref('stg_trials') }} t
join {{ ref('dim_users') }} u using (user_id)
